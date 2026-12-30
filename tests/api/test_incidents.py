"""Routes /api/v1/incidents : authentification, filtres, détail et 404 RFC 9457."""

import uuid
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime

import pytest
from conftest import token
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_session_factory
from traffic_agent.api.errors import PROBLEM_MEDIA_TYPE
from traffic_agent.api.main import app
from traffic_agent.api.routers import incidents as incidents_router
from traffic_agent.services.incidents import IncidentFilters, IncidentPage
from traffic_agent.storage.models import Incident


def no_database() -> Callable[[], None]:
    def open_session() -> None:
        raise AssertionError("la base ne doit pas être utilisée pour ce refus")

    return open_session


def test_incidents_sans_jeton_refuse(client: TestClient) -> None:
    assert client.get("/api/v1/incidents").status_code == 401
    assert client.get("/api/v1/incidents/1").status_code == 401


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"start": "2026-12-27T08:00:00"}, "fuseau"),
        ({"end": "2026-12-27T08:00:00"}, "fuseau"),
        ({"start": "2026-12-27T09:00:00Z", "end": "2026-12-27T08:00:00Z"}, "précéder"),
        ({"rule_type": "inconnue"}, "Requête invalide"),
        ({"severity": "critique"}, "Requête invalide"),
        ({"vlm_status": "autre"}, "Requête invalide"),
        ({"limit": "0"}, "Requête invalide"),
        ({"limit": "501"}, "Requête invalide"),
    ],
)
def test_incidents_parametres_refuses(
    client: TestClient, params: dict[str, str], message: str
) -> None:
    app.dependency_overrides[get_session_factory] = no_database
    r = client.get(
        "/api/v1/incidents", params=params, headers={"Authorization": f"Bearer {token(client)}"}
    )
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_incidents_liste_et_detail_serialises(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = uuid.uuid4()
    now = datetime(2026, 12, 27, 9, 0, tzinfo=UTC)
    fake_inc = Incident(
        id=7,
        job_id=job_id,
        camera_id="demo-autoroute",
        rule_type="wrong_way",
        severity="high",
        video_time_s=4.5,
        occurred_at=now,
        summary="Contre-sens détecté",
        details={"line_id": "vers_camera", "tracker_id": 12},
        frame_path=None,
        vlm_status="not_requested",
        vlm_summary=None,
        created_at=now,
    )
    captured: list[IncidentFilters] = []

    def fake_list(_session: object, filters: IncidentFilters) -> IncidentPage:
        captured.append(filters)
        return IncidentPage(items=[fake_inc], total=1, excluded_without_time=0)

    def fake_get(_session: object, incident_id: int) -> Incident | None:
        return fake_inc if incident_id == 7 else None

    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(object())
    monkeypatch.setattr(incidents_router, "list_incidents", fake_list)
    monkeypatch.setattr(incidents_router, "get_incident", fake_get)

    headers = {"Authorization": f"Bearer {token(client)}"}
    r = client.get(
        "/api/v1/incidents",
        params={"camera_id": "demo-autoroute", "severity": "high"},
        headers=headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == 7
    assert body["items"][0]["rule_type"] == "wrong_way"
    assert captured == [IncidentFilters(camera_id="demo-autoroute", severity="high")]

    r_ok = client.get("/api/v1/incidents/7", headers=headers)
    assert r_ok.status_code == 200
    assert r_ok.json()["summary"] == "Contre-sens détecté"

    r_404 = client.get("/api/v1/incidents/999", headers=headers)
    assert r_404.status_code == 404
    assert r_404.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)
