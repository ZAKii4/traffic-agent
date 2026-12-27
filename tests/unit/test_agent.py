"""Tests unitaires de l'Agent IA : intentions, client LLM mocké et fabriques."""

import httpx
import pytest
from pydantic import SecretStr

from traffic_agent.agent import (
    HashEmbedder,
    OpenAICompatibleEmbedder,
    OpenAICompatibleLlm,
    build_embedder,
    build_llm,
    classify_intent,
)
from traffic_agent.settings import AgentSettings


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Combien de camions sont passés aujourd'hui ?", "stats"),
        ("Quels incidents critiques ont été détectés ?", "incidents"),
        ("Que dit la loi 52-05 sur les contraventions de 1re classe ?", "law"),
        ("Combien de contre-sens et quelle sanction selon la loi 52-05 ?", "mixed"),
        ("Bonjour", "mixed"),
    ],
)
def test_classify_intent(question: str, expected: str) -> None:
    assert classify_intent(question) == expected


def test_openai_compatible_llm_complete() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/chat/completions"
        assert req.headers["Authorization"] == "Bearer sk-test"
        return httpx.Response(200, json={"choices": [{"message": {"content": "Réponse sourcée."}}]})

    http = httpx.Client(base_url="http://llm.local", transport=httpx.MockTransport(handler))
    llm = OpenAICompatibleLlm("http://llm.local", "demo-model", api_key="sk-test", http_client=http)
    assert llm.complete("sys", "user") == "Réponse sourcée."


def test_fabriques_par_defaut_et_configurees() -> None:
    default = AgentSettings()
    assert isinstance(build_embedder(default), HashEmbedder)
    assert build_llm(default) is None

    configured = AgentSettings(
        agent_llm_base_url="http://127.0.0.1:11434/v1",
        agent_llm_api_key=SecretStr("cle"),
        agent_llm_model="qwen2.5",
        agent_embedding_base_url="http://127.0.0.1:11434/v1",
    )
    assert isinstance(build_embedder(configured), OpenAICompatibleEmbedder)
    llm = build_llm(configured)
    assert isinstance(llm, OpenAICompatibleLlm) and llm.provider_name == "qwen2.5"
