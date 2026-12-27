"""Tests unitaires du client HTTP de l'interface Streamlit (sans réseau)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from traffic_agent.ui.client import ApiError, TrafficApiClient


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], token: str | None = "jwt-token"
) -> TrafficApiClient:
    transport = httpx.MockTransport(handler)
    http = httpx.Client(base_url="http://test.local", transport=transport)
    return TrafficApiClient("http://test.local", token=token, http_client=http)


def test_login_stocke_le_jeton() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/v1/auth/token"
        return httpx.Response(200, json={"access_token": "secret-jwt", "token_type": "bearer"})

    client = make_client(handler, token=None)
    jwt = client.login("admin", "pass")
    assert jwt == "secret-jwt"
    assert client.token == "secret-jwt"


def test_ready_accepte_200_et_503() -> None:
    payload: dict[str, Any] = {
        "status": "not_ready",
        "checks": {"model": "ok", "database": "ok", "queue": "unavailable"},
    }
    client = make_client(lambda _: httpx.Response(503, json=payload))
    res = client.ready()
    assert res.status == "not_ready"
    assert res.checks["queue"] == "unavailable"


def test_erreur_rfc9457_est_convertie_en_api_error() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            headers={"Retry-After": "42", "X-Request-ID": "req-1"},
            json={
                "type": "about:blank",
                "title": "Too Many Requests",
                "status": 429,
                "detail": "Limite de débit atteinte.",
                "request_id": "req-1",
            },
        )

    client = make_client(handler)
    with pytest.raises(ApiError) as exc_info:
        client.login("admin", "mauvais")
    err = exc_info.value
    assert err.status_code == 429
    assert err.detail == "Limite de débit atteinte."
    assert err.request_id == "req-1"
    assert err.retry_after == "42"


def test_routes_principales_transmettent_jeton_et_filtres() -> None:
    job_id = str(uuid.uuid4())
    seen: list[tuple[str, str, dict[str, str]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("Authorization") == "Bearer jwt-token"
        seen.append((req.method, req.url.path, dict(req.url.params)))
        if req.url.path == "/api/v1/cameras":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "items": [
                        {
                            "id": "demo-autoroute",
                            "description": "Demo",
                            "stride": 1,
                            "classes": [2],
                            "lines": [{"id": "l1", "x1": 0.0, "y1": 0.5, "x2": 1.0, "y2": 0.5}],
                        }
                    ],
                },
            )
        if req.url.path == "/api/v1/count/image":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "by_class": {"car": 1},
                    "detections": [{"class_name": "car", "confidence": 0.9, "box": [1, 2, 30, 40]}],
                },
            )
        if req.url.path == "/api/v1/videos":
            return httpx.Response(
                202,
                json={
                    "job_id": job_id,
                    "status": "pending",
                    "status_url": f"/api/v1/jobs/{job_id}",
                },
            )
        if req.url.path == "/api/v1/jobs":
            return httpx.Response(200, json={"items": [], "total": 0, "limit": 20, "offset": 0})
        if req.url.path == "/api/v1/stats":
            return httpx.Response(
                200,
                json={
                    "total": 4,
                    "excluded_without_time": 0,
                    "by_class": {"car": 4},
                    "by_direction": {"in": 4},
                    "by_line": {"l1": 4},
                    "by_camera": {"demo-autoroute": 4},
                    "series": [],
                },
            )
        if req.url.path == "/api/v1/events/export":
            return httpx.Response(200, content=b"id,class_name\n1,car\n")
        if req.url.path == "/api/v1/incidents":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": 1,
                            "job_id": job_id,
                            "camera_id": "demo-autoroute",
                            "rule_type": "wrong_way",
                            "severity": "high",
                            "video_time_s": 3.0,
                            "occurred_at": None,
                            "summary": "Contre-sens",
                            "details": {},
                            "frame_path": None,
                            "vlm_status": "not_requested",
                            "vlm_summary": None,
                            "created_at": "2026-12-27T10:00:00Z",
                        }
                    ],
                    "total": 1,
                    "limit": 100,
                    "offset": 0,
                    "excluded_without_time": 0,
                },
            )
        if req.url.path == "/api/v1/agent/ask":
            return httpx.Response(
                200,
                json={
                    "answer": "10 passages comptés.",
                    "intent": "stats",
                    "provider": "local",
                    "sql_used": "SELECT COUNT(*) AS done_jobs FROM jobs WHERE status = 'done'",
                    "data": {"stats": {"total": 10}},
                    "law_sources": [],
                },
            )
        return httpx.Response(404, content=json.dumps({"detail": "introuvable"}))

    client = make_client(handler)
    assert client.list_cameras().total == 1
    assert client.count_image("img.png", b"png", "image/png").total == 1
    assert str(client.upload_video("v.mp4", b"mp4", "video/mp4", "demo-autoroute").job_id) == job_id
    assert client.list_jobs(camera_id="demo-autoroute", status="done", limit=20).total == 0
    assert client.get_stats(camera_id="demo-autoroute", bucket="hour").total == 4
    assert b"id,class_name" in client.export_events_csv(camera_id="demo-autoroute")
    assert client.list_incidents(severity="high").total == 1
    assert client.ask_agent("Bilan du trafic ?", camera_id="demo-autoroute").provider == "local"
    assert (
        "GET",
        "/api/v1/stats",
        {"camera_id": "demo-autoroute", "all_runs": "false", "bucket": "hour"},
    ) in seen
