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


def test_export_sans_jeton_refuse(client: TestClient) -> None:
    assert client.get("/api/v1/events/export").status_code == 401


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"start": "2026-12-22T08:00:00"}, "fuseau"),
        ({"start": "2026-12-22T09:00:00Z", "end": "2026-12-22T08:00:00Z"}, "précéder"),
        ({"limit": "0"}, "Requête invalide"),
        ({"limit": "50001"}, "Requête invalide"),
    ],
)
def test_export_parametres_refuses(
    client: TestClient, params: dict[str, str], message: str
) -> None:
    app.dependency_overrides[get_session_factory] = no_database
    r = client.get(
        "/api/v1/events/export", params=params, headers={"Authorization": f"Bearer {token(client)}"}
    )
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_export_renvoie_csv_telechargeable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import csv
    import io
    import uuid
    from contextlib import nullcontext
    from datetime import UTC, datetime

    from traffic_agent.api.routers import events as events_router
    from traffic_agent.services.events import EventFilters, EventPage, EventRow
    from traffic_agent.storage.models import CrossingEvent

    job_id = uuid.uuid4()
    captured: list[EventFilters] = []

    def fake_list_events(_session: object, filters: EventFilters) -> EventPage:
        captured.append(filters)
        row = EventRow(
            event=CrossingEvent(
                id=42,
                job_id=job_id,
                line_id="vers_camera",
                direction="in",
                tracker_id=3,
                class_name="car",
                video_time_s=1.25,
                occurred_at=datetime(2026, 12, 22, 7, 0, 1, tzinfo=UTC),
            ),
            camera_id="demo-autoroute",
        )
        return EventPage(items=[row], total=1, excluded_without_time=0)

    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(object())
    monkeypatch.setattr(events_router, "list_events", fake_list_events)

    r = client.get(
        "/api/v1/events/export",
        params={"camera_id": "demo-autoroute", "limit": "50"},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="events.csv"'
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 1
    assert rows[0]["id"] == "42"
    assert rows[0]["job_id"] == str(job_id)
    assert rows[0]["occurred_at"] == "2026-12-22T07:00:01Z"
    assert captured == [EventFilters(camera_id="demo-autoroute", limit=50, offset=0)]
