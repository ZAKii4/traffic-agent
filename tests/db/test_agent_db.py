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
