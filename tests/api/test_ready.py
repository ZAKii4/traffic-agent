"""Route /ready : le service est prêt quand le modèle, la base et la file répondent."""

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from conftest import PASSWORD, SECRET
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_job_queue, get_session_factory
from traffic_agent.api.main import app
from traffic_agent.services import readiness
from traffic_agent.settings import Settings, get_settings

SECRET_URL_FRAGMENT = "mot-de-passe-base"


class FakeSession:
    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, statement: Any) -> None:
        return None


def working_database() -> Callable[[], FakeSession]:
    return FakeSession


def broken_database() -> Callable[[], FakeSession]:
    def open_session() -> FakeSession:
        # Le message d'erreur d'un pilote peut contenir l'URL : il ne doit jamais sortir.
        raise ConnectionError(f"postgresql://traffic:{SECRET_URL_FRAGMENT}@postgres/traffic")

    return open_session


class FakeQueue:
    def __init__(self, behaviour: str = "ok") -> None:
        self.behaviour = behaviour

    async def ping(self) -> None:
        if self.behaviour == "down":
            raise ConnectionError(f"redis://:{SECRET_URL_FRAGMENT}@redis:6379/0")
        if self.behaviour == "hang":
            await asyncio.sleep(10)


def use(database: Callable[[], Callable[[], FakeSession]], queue: FakeQueue) -> None:
    app.dependency_overrides[get_session_factory] = database
    app.dependency_overrides[get_job_queue] = lambda: queue


def test_pret_quand_base_et_file_repondent(client: TestClient) -> None:
    use(working_database, FakeQueue())
    r = client.get("/ready")
    assert r.status_code == 200
    # Modèle désactivé par configuration (tests) : ce n'est pas une panne.
    assert r.json() == {
        "status": "ready",
        "checks": {"model": "disabled", "database": "ok", "queue": "ok"},
    }


def test_base_injoignable_donne_503_sans_secret(client: TestClient) -> None:
    use(broken_database, FakeQueue())
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["status"] == "not_ready"
    assert r.json()["checks"] == {"model": "disabled", "database": "unavailable", "queue": "ok"}
    assert SECRET_URL_FRAGMENT not in r.text


def test_file_injoignable_donne_503_sans_secret(client: TestClient) -> None:
    use(working_database, FakeQueue("down"))
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["queue"] == "unavailable"
    assert SECRET_URL_FRAGMENT not in r.text


def test_file_bloquee_ne_bloque_pas_la_route(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(readiness, "CHECK_TIMEOUT_S", 0.05)
    use(working_database, FakeQueue("hang"))
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["queue"] == "unavailable"


def test_modele_attendu_mais_absent_donne_503(client: TestClient) -> None:
    use(working_database, FakeQueue())
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, api_password=PASSWORD, load_model=True
    )
    r = client.get("/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["model"] == "unavailable"


def test_ready_sans_authentification(client: TestClient) -> None:
    """Docker et le futur reverse proxy interrogent /ready sans jeton."""
    use(working_database, FakeQueue())
    assert client.get("/ready").status_code == 200
