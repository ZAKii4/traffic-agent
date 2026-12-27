"""Évaluation du RAG juridique pgvector (Loi 52-05 / Loi 09-08) sur PostgreSQL 16."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.agent import (
    HashEmbedder,
    ingest_law_corpus,
    load_law_corpus,
    search_law_chunks,
)

pytestmark = pytest.mark.db

BENCHMARK_QUESTIONS: list[tuple[str, str]] = [
    ("Quelle amende pour circulation à contre-sens sur autoroute ?", "contre_sens"),
    ("Règles sur l'arrêt ou stationnement dangereux gênant la circulation", "congestion"),
    ("Excès de vitesse grave et retrait de points permis de conduire", "vitesse"),
    ("Restrictions de circulation des camions et poids lourds en ville", "poids_lourds"),
    ("Obligation de porter un casque pour les motos et scooters", "deux_roues"),
    ("Protection des données personnelles CNDP floutage visages plaques", "vie_privee"),
]


def test_rappel_top3_rag_juridique_marocain(session_factory: sessionmaker[Session]) -> None:
    embedder = HashEmbedder()
    articles = load_law_corpus()
    with session_factory() as session:
        ingest_law_corpus(session, articles, embedder)
        hits = 0
        for question, expected_category in BENCHMARK_QUESTIONS:
            matches = search_law_chunks(session, question, embedder, top_k=3)
            if any(m.category == expected_category for m in matches):
                hits += 1
        assert hits == len(BENCHMARK_QUESTIONS)
