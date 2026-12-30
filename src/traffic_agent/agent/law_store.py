"""Ingestion et recherche vectorielle (pgvector) sur le corpus juridique marocain."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from traffic_agent.agent.embeddings import EmbedderLike
from traffic_agent.storage.models import LawChunk

DEFAULT_LAW_CORPUS = Path("configs/moroccan_traffic_law.yaml")


class LawArticle(BaseModel):
    code_ref: str = Field(min_length=1, max_length=32)
    article: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=256)
    category: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1)


class LawCorpus(BaseModel):
    articles: list[LawArticle] = Field(min_length=1)


@dataclass(frozen=True)
class LawMatch:
    """Article retourné par la recherche vectorielle pgvector."""

    code_ref: str
    article: str
    title: str
    category: str
    content: str
    similarity: float


def load_law_corpus(path: str | Path = DEFAULT_LAW_CORPUS) -> list[LawArticle]:
    """Lit et valide le fichier YAML du corpus réglementaire."""
    with Path(path).open(encoding="utf-8") as f:
        return LawCorpus.model_validate(yaml.safe_load(f)).articles


def _chunk_text(article: LawArticle) -> str:
    return (
        f"{article.code_ref} {article.article} {article.title} {article.category} {article.content}"
    )


def ingest_law_corpus(
    session: Session,
    articles: list[LawArticle],
    embedder: EmbedderLike,
) -> int:
    """Insère ou met à jour les articles vectorisés dans `law_chunks` (idempotent)."""
    upserted = 0
    for art in articles:
        vector = embedder.embed(_chunk_text(art))
        existing = session.scalar(
            select(LawChunk).where(
                LawChunk.code_ref == art.code_ref, LawChunk.article == art.article
            )
        )
        if existing is None:
            session.add(
                LawChunk(
                    code_ref=art.code_ref,
                    article=art.article,
                    title=art.title,
                    category=art.category,
                    content=art.content,
                    embedding=vector,
                )
            )
        else:
            existing.title = art.title
            existing.category = art.category
            existing.content = art.content
            existing.embedding = vector
        upserted += 1
    session.commit()
    return upserted


def search_law_chunks(
    session: Session,
    query: str,
    embedder: EmbedderLike,
    *,
    top_k: int = 3,
    min_similarity: float = 0.0,
) -> list[LawMatch]:
    """Recherche les `top_k` articles les plus proches par distance cosinus pgvector."""
    query_vec = embedder.embed(query)
    distance = LawChunk.embedding.cosine_distance(query_vec)
    rows = session.execute(
        select(LawChunk, distance.label("distance")).order_by(distance).limit(top_k)
    ).all()
    matches: list[LawMatch] = []
    for chunk, dist in rows:
        similarity = round(max(0.0, 1.0 - float(dist)), 4)
        if similarity >= min_similarity:
            matches.append(
                LawMatch(
                    code_ref=chunk.code_ref,
                    article=chunk.article,
                    title=chunk.title,
                    category=chunk.category,
                    content=chunk.content,
                    similarity=similarity,
                )
            )
    return matches
