"""Tests PostgreSQL + pgvector : corpus juridique, recherche cosinus et SQL lecture seule."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.agent.embeddings import HashEmbedder
from traffic_agent.agent.law_store import ingest_law_corpus, load_law_corpus, search_law_chunks
from traffic_agent.agent.sql_guard import SqlSafetyError, execute_readonly_query
from traffic_agent.storage.models import Job

pytestmark = pytest.mark.db


def test_ingestion_idempotente_et_recherche_pgvector(
    session_factory: sessionmaker[Session],
) -> None:
    articles = load_law_corpus()
    embedder = HashEmbedder()
    with session_factory() as session:
        n1 = ingest_law_corpus(session, articles, embedder)
        n2 = ingest_law_corpus(session, articles, embedder)
        assert n1 == n2 == len(articles)

        contre_sens = search_law_chunks(
            session, "Quelle est l'amende pour circulation à contre-sens ?", embedder, top_k=2
        )
        assert contre_sens[0].category == "contre_sens"
        assert contre_sens[0].code_ref == "Loi 52-05"

        vie_privee = search_law_chunks(
            session, "Obligations CNDP pour le floutage des visages et plaques", embedder, top_k=2
        )
        assert vie_privee[0].code_ref == "Loi 09-08"


def test_execute_readonly_query_lit_et_bloque_toute_ecriture(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        session.add(Job(camera_id="cam-sql", video_sha256="f" * 64, status="done"))
        session.commit()

    with session_factory() as session:
        rows = execute_readonly_query(
            session, "SELECT camera_id, status FROM jobs WHERE camera_id = 'cam-sql'"
        )
        assert rows == [{"camera_id": "cam-sql", "status": "done"}]

        with pytest.raises(SqlSafetyError):
            execute_readonly_query(session, "DELETE FROM jobs")


def test_ask_agent_bout_en_bout_stats_incidents_et_rag(
    session_factory: sessionmaker[Session],
) -> None:
    from datetime import UTC, datetime

    from traffic_agent.agent import ask_agent
    from traffic_agent.storage.models import CrossingEvent, Incident

    now = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
    with session_factory() as session:
        job = Job(
            camera_id="demo-autoroute",
            video_sha256="1" * 64,
            status="done",
            finished_at=now,
            recorded_at=now,
        )
        job.events = [
            CrossingEvent(
                line_id="vers_camera",
                direction="in",
                tracker_id=1,
                class_name="car",
                video_time_s=1.0,
                occurred_at=now,
            ),
            CrossingEvent(
                line_id="vers_camera",
                direction="out",
                tracker_id=2,
                class_name="truck",
                video_time_s=2.0,
                occurred_at=now,
            ),
        ]
        job.incidents = [
            Incident(
                camera_id="demo-autoroute",
                rule_type="wrong_way",
                severity="high",
                video_time_s=2.0,
                occurred_at=now,
                summary="Contre-sens truck #2",
                details={"tracker_id": 2},
            )
        ]
        session.add(job)
        session.commit()

    embedder = HashEmbedder()
    with session_factory() as session:
        res = ask_agent(
            session,
            "Combien de véhicules, quels contre-sens et quelle sanction selon la loi 52-05 ?",
            embedder=embedder,
            camera_id="demo-autoroute",
        )
    assert res.intent == "mixed"
    assert res.provider == "local"
    assert res.data["stats"]["total"] == 2
    assert res.data["done_jobs"] == 1
    assert res.data["incidents_total"] == 1
    assert any(src.code_ref == "Loi 52-05" for src in res.law_sources)
    assert "700 dirhams" in res.answer or "Loi 52-05" in res.answer
