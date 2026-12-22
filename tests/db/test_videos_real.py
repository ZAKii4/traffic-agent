"""Référence de non-régression par l'API : vraie vidéo, vrai modèle, vraie file, vraie base.

Chaîne de production : API → Redis → worker arq → PostgreSQL.
Lancer avec `make test-slow` (base et Redis démarrés automatiquement). Sauté si la vidéo de
démo ou les poids sont absents (ils ne sont pas versionnés).
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from arq.worker import Worker
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.api.deps import get_job_queue, get_session_factory
from traffic_agent.api.main import app
from traffic_agent.api.rate_limit import limiter
from traffic_agent.services.queue import ArqJobQueue, deserialize, redis_settings, serialize
from traffic_agent.settings import DetectorSettings, Settings, WorkerConfig, get_settings
from traffic_agent.storage.models import CrossingEvent
from traffic_agent.worker import WorkerSettings

pytestmark = [pytest.mark.slow, pytest.mark.db]

ROOT = Path(__file__).parents[2]
VIDEO = ROOT / "vehicles.mp4"
REFERENCE = ROOT / "tests" / "reference" / "demo-autoroute.jsonl"
PASSWORD = "mot-de-passe-de-test"
SECRET = "secret-de-test-suffisamment-long-pour-hs256"


@pytest.fixture
def worker_ctx(session_factory: sessionmaker[Session]) -> dict[str, Any]:
    weights = ROOT / DetectorSettings().model_weights
    if not (VIDEO.is_file() and weights.is_file()):
        pytest.skip("vehicles.mp4 ou les poids du modèle sont absents")
    from traffic_agent.vision.detector import build_detector

    return {
        "config": WorkerConfig(cameras_config=str(ROOT / "configs" / "cameras.yaml")),
        "session_factory": session_factory,
        "detector": build_detector(DetectorSettings(model_weights=str(weights))),
    }


@pytest.fixture
def api(
    tmp_path: Path,
    session_factory: sessionmaker[Session],
    redis_url: str,
    worker_ctx: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    settings = Settings(
        jwt_secret=SECRET,
        api_password=PASSWORD,
        load_model=False,
        cameras_config=str(ROOT / "configs" / "cameras.yaml"),
        upload_dir=str(tmp_path / "uploads"),
        redis_url=SecretStr(redis_url),
    )
    queue = ArqJobQueue(settings.redis_url)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    get_settings.cache_clear()
    limiter.reset()
    monkeypatch.setenv("TA_JWT_SECRET", SECRET)
    monkeypatch.setenv("TA_API_PASSWORD", PASSWORD)
    monkeypatch.setenv("TA_LOAD_MODEL", "false")
    with TestClient(app) as client:
        r = client.post("/api/v1/auth/token", data={"username": "admin", "password": PASSWORD})
        client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield client
        client.portal.call(queue.close)
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    limiter.reset()


def reference() -> list[tuple[str, str, int, str, float]]:
    rows = [json.loads(line) for line in REFERENCE.read_text(encoding="utf-8").splitlines()]
    return [
        (r["line_id"], r["direction"], r["track_id"], r["class_name"], round(r["video_time_s"], 6))
        for r in rows
    ]


def test_deux_envois_de_la_demo_reference_par_job_et_events_sans_doublon(
    api: TestClient,
    session_factory: sessionmaker[Session],
    redis_url: str,
    worker_ctx: dict[str, Any],
) -> None:
    job_ids = []
    for _ in range(2):
        with VIDEO.open("rb") as f:
            r = api.post(
                "/api/v1/videos",
                files={"file": ("vehicles.mp4", f, "video/mp4")},
                data={"camera_id": "demo-autoroute"},
            )
        assert r.status_code == 202, r.text
        job_ids.append(r.json()["job_id"])

    Worker(
        functions=WorkerSettings.functions,
        redis_settings=redis_settings(SecretStr(redis_url)),
        burst=True,
        handle_signals=False,
        max_jobs=WorkerSettings.max_jobs,
        job_serializer=serialize,
        job_deserializer=deserialize,
        ctx=worker_ctx,
        poll_delay=0.05,
    ).run()

    with session_factory() as session:
        for job_id in job_ids:
            job = api.get(f"/api/v1/jobs/{job_id}").json()
            assert job["status"] == "done", job["error"]
            assert job["total"] == 10
            events = session.scalars(
                select(CrossingEvent)
                .where(CrossingEvent.job_id == job_id)
                .order_by(CrossingEvent.video_time_s, CrossingEvent.id)
            ).all()
            obtenus = [
                (e.line_id, e.direction, e.tracker_id, e.class_name, round(e.video_time_s, 6))
                for e in events
            ]
            assert obtenus == reference()
        assert session.scalar(select(func.count()).select_from(CrossingEvent)) == 20

    # Décision du 30/11 : la même vidéo envoyée deux fois n'est comptée qu'une fois par défaut.
    assert api.get("/api/v1/events").json()["total"] == 10
    assert api.get("/api/v1/events", params={"all_runs": "true"}).json()["total"] == 20
