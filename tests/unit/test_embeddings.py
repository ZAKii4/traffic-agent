"""Tests unitaires des embeddings locaux et OpenAI-compatibles."""

import math

import httpx
import pytest

from traffic_agent.agent.embeddings import (
    EMBEDDING_DIM,
    HashEmbedder,
    OpenAICompatibleEmbedder,
)


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_hash_embedder_est_unitaire_et_rapproche_les_themes() -> None:
    emb = HashEmbedder()
    v_contre_sens = emb.embed("circulation à contre-sens sur autoroute loi 52-05")
    v_question = emb.embed("Quelle sanction pour contre-sens ?")
    v_vie_privee = emb.embed("floutage des visages et plaques loi 09-08 CNDP")

    assert len(v_contre_sens) == EMBEDDING_DIM
    assert math.isclose(sum(x * x for x in v_contre_sens), 1.0, rel_tol=1e-6)
    assert cosine(v_question, v_contre_sens) > cosine(v_question, v_vie_privee)


def test_openai_compatible_embedder_valide_la_dimension() -> None:
    transport = httpx.MockTransport(
        lambda _req: httpx.Response(200, json={"data": [{"embedding": [0.1] * 4}]})
    )
    http = httpx.Client(base_url="http://llm.local", transport=transport)
    emb = OpenAICompatibleEmbedder("http://llm.local", "test-model", dim=4, http_client=http)
    assert emb.embed("bonjour") == [0.1, 0.1, 0.1, 0.1]

    wrong = OpenAICompatibleEmbedder("http://llm.local", "test-model", dim=8, http_client=http)
    with pytest.raises(ValueError, match="Dimension"):
        wrong.embed("bonjour")
