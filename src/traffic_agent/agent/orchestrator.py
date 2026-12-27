"""Orchestrateur de l'Agent IA : statistiques SQL lecture seule, incidents et RAG pgvector."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from traffic_agent.agent.embeddings import EmbedderLike, normalize_text
from traffic_agent.agent.law_store import (
    DEFAULT_LAW_CORPUS,
    LawMatch,
    ingest_law_corpus,
    load_law_corpus,
    search_law_chunks,
)
from traffic_agent.agent.llm import LlmLike
from traffic_agent.agent.sql_guard import execute_readonly_query
from traffic_agent.services.events import StatsFilters, get_traffic_stats
from traffic_agent.services.incidents import IncidentFilters, list_incidents
from traffic_agent.storage.models import LawChunk

log = structlog.get_logger(__name__)

Intent = Literal["stats", "incidents", "law", "mixed"]

_LAW_TERMS = (
    "loi", "52-05", "09-08", "article", "amende", "sanction", "contravention", "code de la route",
    "cndp", "vie privee", "donnees personnelles", "floutage", "plaque", "visage", "permis",
    "casque", "delit", "interdit", "autoroute", "reglement", "reglementaire", "juridique",
)  # fmt: skip
_INCIDENT_TERMS = (
    "incident", "alerte", "anomalie", "contre-sens", "contresens", "congestion", "bouchon",
    "embouteillage", "silence", "panne", "critique", "vlm",
)  # fmt: skip
_STATS_TERMS = (
    "combien", "total", "trafic", "passage", "stat", "statistique", "voiture", "camion",
    "poids lourd", "bus", "moto", "velo", "heure", "pointe", "par classe", "sens", "camera",
    "resume", "bilan", "rapport", "evolution", "debit",
)  # fmt: skip

_SYSTEM_PROMPT = (
    "Tu es l'assistant IA de Traffic Agent (analyse du trafic routier marocain). "
    "Réponds en français clair et concis en t'appuyant UNIQUEMENT sur les faits JSON fournis "
    "(statistiques SQL, incidents et extraits du Code de la Route marocain Loi 52-05 / Loi 09-08). "
    "N'invente aucun chiffre ni aucun numéro d'article. Cite explicitement les articles pertinents."
)


@dataclass(frozen=True)
class AgentAnswer:
    """Réponse structurée et sourcée de l'Agent IA."""

    answer: str
    intent: Intent
    provider: str
    sql_used: str | None
    data: dict[str, Any]
    law_sources: list[LawMatch]


def classify_intent(question: str) -> Intent:
    """Détermine quels outils activer (statistiques, incidents, RAG juridique, ou combinaison)."""
    norm = normalize_text(question)
    has_law = any(term in norm for term in _LAW_TERMS)
    has_inc = any(term in norm for term in _INCIDENT_TERMS)
    has_stats = any(term in norm for term in _STATS_TERMS)

    active = sum((has_law, has_inc, has_stats))
    if active == 0:
        return "mixed"
    if active > 1:
        return "mixed"
    if has_law:
        return "law"
    if has_inc:
        return "incidents"
    return "stats"


def _ensure_law_corpus_loaded(
    session: Session, embedder: EmbedderLike, corpus_path: str | Path
) -> None:
    count = session.scalar(select(func.count()).select_from(LawChunk)) or 0
    if count == 0 and Path(corpus_path).is_file():
        ingest_law_corpus(session, load_law_corpus(corpus_path), embedder)


def _format_local_answer(
    intent: Intent,
    data: dict[str, Any],
    law_sources: list[LawMatch],
) -> str:
    sections: list[str] = []

    stats = data.get("stats")
    if isinstance(stats, dict):
        total = stats["total"]
        by_class = stats["by_class"]
        by_dir = stats["by_direction"]
        done_jobs = data.get("done_jobs", 0)
        cls_txt = ", ".join(f"{k}: {v}" for k, v in by_class.items()) or "aucun passage"
        dir_txt = ", ".join(f"{k}: {v}" for k, v in by_dir.items()) or "aucun"
        sections.append(
            f"**Statistiques trafic ({done_jobs} job(s) terminé(s)) :** "
            f"{total} passage(s) dédupliqué(s) — par classe ({cls_txt}) ; par sens ({dir_txt})."
        )

    incidents = data.get("incidents")
    if isinstance(incidents, list):
        total_inc = data.get("incidents_total", len(incidents))
        if not incidents:
            sections.append("**Incidents :** aucun incident détecté pour les filtres demandés.")
        else:
            lines = [f"**Incidents ({total_inc} détecté(s)) :**"]
            for inc in incidents[:5]:
                lines.append(
                    f"- [{inc['severity'].upper()}] `{inc['rule_type']}` "
                    f"({inc['camera_id']}) : {inc['summary']}"
                )
            sections.append("\n".join(lines))

    if law_sources:
        lines = ["**Références réglementaires (RAG pgvector) :**"]
        for src in law_sources:
            lines.append(
                f"- **{src.code_ref} — {src.article}** (*{src.title}*, "
                f"similarité {src.similarity:.2f}) : {src.content}"
            )
        sections.append("\n".join(lines))

    if not sections:
        return (
            "Aucune donnée correspondante n'a été trouvée pour cette question "
            f"(intention : {intent})."
        )
    return "\n\n".join(sections)


def ask_agent(
    session: Session,
    question: str,
    *,
    embedder: EmbedderLike,
    llm: LlmLike | None = None,
    camera_id: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    law_corpus_path: str | Path = DEFAULT_LAW_CORPUS,
    top_k_law: int = 3,
    sql_timeout_ms: int = 5000,
) -> AgentAnswer:
    """Répond à une question naturelle en combinant SQL lecture seule, incidents et RAG pgvector."""
    intent = classify_intent(question)
    data: dict[str, Any] = {}
    sql_used: str | None = None
    law_sources: list[LawMatch] = []

    if intent in ("stats", "mixed"):
        stats = get_traffic_stats(
            session,
            StatsFilters(
                camera_id=camera_id,
                start=start,
                end=end,
                bucket="hour" if (start is not None or end is not None) else None,
            ),
        )
        data["stats"] = {
            "total": stats.total,
            "excluded_without_time": stats.excluded_without_time,
            "by_class": stats.by_class,
            "by_direction": stats.by_direction,
            "by_line": stats.by_line,
            "by_camera": stats.by_camera,
        }
        sql_used = "SELECT COUNT(*) AS done_jobs FROM jobs WHERE status = 'done'"
        rows = execute_readonly_query(session, sql_used, timeout_ms=sql_timeout_ms, max_rows=10)
        data["done_jobs"] = int(rows[0]["done_jobs"]) if rows else 0

    if intent in ("incidents", "mixed"):
        page = list_incidents(
            session,
            IncidentFilters(camera_id=camera_id, start=start, end=end, limit=10),
        )
        data["incidents_total"] = page.total
        data["incidents"] = [
            {
                "id": inc.id,
                "camera_id": inc.camera_id,
                "rule_type": inc.rule_type,
                "severity": inc.severity,
                "video_time_s": inc.video_time_s,
                "summary": inc.summary,
                "vlm_status": inc.vlm_status,
            }
            for inc in page.items
        ]

    if intent in ("law", "mixed") or data.get("incidents"):
        _ensure_law_corpus_loaded(session, embedder, law_corpus_path)
        law_sources = search_law_chunks(session, question, embedder, top_k=top_k_law)

    provider = "local"
    if llm is not None:
        context_payload = {
            "question": question,
            "intent": intent,
            "data": data,
            "law_sources": [
                {
                    "code_ref": s.code_ref,
                    "article": s.article,
                    "title": s.title,
                    "content": s.content,
                }
                for s in law_sources
            ],
        }
        user_prompt = (
            "Question utilisateur :\n"
            f"{question}\n\n"
            "Faits vérifiés (JSON) :\n"
            f"{json.dumps(context_payload, ensure_ascii=False, indent=2)}"
        )
        try:
            answer_text = llm.complete(_SYSTEM_PROMPT, user_prompt)
            provider = llm.provider_name
        except Exception as exc:
            log.warning("agent_llm_indisponible", erreur=type(exc).__name__)
            answer_text = _format_local_answer(intent, data, law_sources)
    else:
        answer_text = _format_local_answer(intent, data, law_sources)

    return AgentAnswer(
        answer=answer_text,
        intent=intent,
        provider=provider,
        sql_used=sql_used,
        data=data,
        law_sources=law_sources,
    )
