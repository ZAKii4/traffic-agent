"""Route /api/v1/stats : authentification, validation des filtres et sérialisation."""

from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime

import pytest
from conftest import token
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_session_factory
from traffic_agent.api.main import app
from traffic_agent.api.routers import stats as stats_router
from traffic_agent.services.events import StatsFilters, TimeBucket, TrafficStats


def no_database() -> Callable[[], None]:
    def open_session() -> None:
        raise AssertionError("la base ne doit pas être utilisée pour ce refus")

    return open_session


def test_stats_sans_jeton_refuse(client: TestClient) -> None:
    assert client.get("/api/v1/stats").status_code == 401


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"start": "2026-12-22T08:00:00"}, "fuseau"),
        ({"end": "2026-12-22T08:00:00"}, "fuseau"),
        ({"start": "2026-12-22T09:00:00Z", "end": "2026-12-22T08:00:00Z"}, "précéder"),
        ({"start": "2026-12-22T08:00:00Z", "end": "2026-12-22T08:00:00Z"}, "précéder"),
        ({"direction": "up"}, "Requête invalide"),
        ({"bucket": "minute"}, "Requête invalide"),
        ({"job_id": "pas-un-uuid"}, "Requête invalide"),
    ],
)
def test_stats_parametres_refuses(client: TestClient, params: dict[str, str], message: str) -> None:
    app.dependency_overrides[get_session_factory] = no_database
    r = client.get(
        "/api/v1/stats", params=params, headers={"Authorization": f"Bearer {token(client)}"}
    )
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_stats_renvoie_agregations_et_serie(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    t0 = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    captured: list[StatsFilters] = []

    def fake_stats(_session: object, filters: StatsFilters) -> TrafficStats:
        captured.append(filters)
        return TrafficStats(
            total=10,
            excluded_without_time=1,
            by_class={"car": 8, "truck": 2},
            by_direction={"in": 7, "out": 3},
            by_line={"s_eloigne": 3, "vers_camera": 7},
            by_camera={"demo-autoroute": 10},
            series=[TimeBucket(bucket_start=t0, count=10)],
        )

    app.dependency_overrides[get_session_factory] = lambda: lambda: nullcontext(object())
    monkeypatch.setattr(stats_router, "get_traffic_stats", fake_stats)

    r = client.get(
        "/api/v1/stats",
        params={"camera_id": "demo-autoroute", "bucket": "hour"},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 200
    assert r.json() == {
        "total": 10,
        "excluded_without_time": 1,
        "by_class": {"car": 8, "truck": 2},
        "by_direction": {"in": 7, "out": 3},
        "by_line": {"s_eloigne": 3, "vers_camera": 7},
        "by_camera": {"demo-autoroute": 10},
        "series": [{"bucket_start": "2026-12-22T08:00:00Z", "count": 10}],
    }
    assert captured == [StatsFilters(camera_id="demo-autoroute", bucket="hour")]
