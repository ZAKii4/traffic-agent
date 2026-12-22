"""Route /events : refus avant toute lecture en base (sans PostgreSQL)."""

from collections.abc import Callable

import pytest
from conftest import token
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_session_factory
from traffic_agent.api.main import app


def no_database() -> Callable[[], None]:
    def open_session() -> None:
        raise AssertionError("la base ne doit pas être utilisée pour ce refus")

    return open_session


def test_sans_jeton_refuse(client: TestClient) -> None:
    assert client.get("/api/v1/events").status_code == 401


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"start": "2026-12-22T08:00:00"}, "fuseau"),
        ({"end": "2026-12-22T08:00:00"}, "fuseau"),
        ({"start": "2026-12-22T09:00:00Z", "end": "2026-12-22T08:00:00Z"}, "précéder"),
        ({"start": "2026-12-22T08:00:00Z", "end": "2026-12-22T08:00:00Z"}, "précéder"),
        ({"limit": "0"}, "Requête invalide"),
        ({"limit": "1001"}, "Requête invalide"),
        ({"offset": "-1"}, "Requête invalide"),
        ({"direction": "up"}, "Requête invalide"),
        ({"job_id": "pas-un-uuid"}, "Requête invalide"),
    ],
)
def test_parametres_refuses(client: TestClient, params: dict[str, str], message: str) -> None:
    app.dependency_overrides[get_session_factory] = no_database
    r = client.get(
        "/api/v1/events", params=params, headers={"Authorization": f"Bearer {token(client)}"}
    )
    assert r.status_code == 422
    assert message in r.json()["detail"]
