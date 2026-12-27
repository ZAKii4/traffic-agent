"""Route POST /api/v1/agent/ask : authentification, validations et sérialisation."""

from collections.abc import Callable
from contextlib import nullcontext

import pytest
from conftest import token
from fastapi.testclient import TestClient

from traffic_agent.agent import AgentAnswer, LawMatch
from traffic_agent.api.deps import get_session_factory
from traffic_agent.api.main import app
from traffic_agent.api.routers import agent as agent_router


def no_database() -> Callable[[], None]:
    def open_session() -> None:
        raise AssertionError("la base ne doit pas être utilisée pour ce refus")

    return open_session


def test_agent_sans_jeton_refuse(client: TestClient) -> None:
    r = client.post("/api/v1/agent/ask", json={"question": "Bilan du trafic ?"})
    assert r.status_code == 401


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"question": "   "}, "vide"),
        ({"question": "x"}, "Requête invalide"),
        ({"question": "Bilan", "start": "2026-12-27T08:00:00"}, "fuseau"),
        ({"question": "Bilan", "end": "2026-12-27T08:00:00"}, "fuseau"),
        (
            {
                "question": "Bilan",
                "start": "2026-12-27T10:00:00Z",
                "end": "2026-12-27T09:00:00Z",
            },
            "précéder",
        ),
        ({"question": "Bilan", "top_k_law": 0}, "Requête invalide"),
    ],
)
def test_agent_requetes_invalides(
    client: TestClient, body: dict[str, object], message: str
) -> None:
    app.dependency_overrides[get_session_factory] = no_database
    r = client.post(
        "/api/v1/agent/ask", json=body, headers={"Authorization": f"Bearer {token(client)}"}
    )
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_agent_renvoie_reponse_sourcee(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_ask(*_args: object, **_kwargs: object) -> AgentAnswer:
        return AgentAnswer(
            answer="10 véhicules comptés ; Art. 184 Loi 52-05.",
            intent="mixed",
            provider="local",
            sql_used="SELECT COUNT(*) AS done_jobs FROM jobs WHERE status = 'done'",
            data={"stats": {"total": 10}, "done_jobs": 1},
            law_sources=[
                LawMatch(
                    code_ref="Loi 52-05",
                    article="Art. 184",
                    title="Contre-sens",
                    category="contre_sens",
                    content="Amende de 700 dirhams.",
                    similarity=0.82,
                )
            ],
        )

    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(object())
    monkeypatch.setattr(agent_router, "ask_agent", fake_ask)

    r = client.post(
        "/api/v1/agent/ask",
        json={"question": "Combien de véhicules et que dit la loi sur le contre-sens ?"},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["intent"] == "mixed"
    assert body["provider"] == "local"
    assert body["data"]["stats"]["total"] == 10
    assert body["law_sources"][0]["code_ref"] == "Loi 52-05"
