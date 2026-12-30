"""Chaîne complète : API → vraie file Redis → vrai worker arq → PostgreSQL (faux détecteur)."""

import signal
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from arq.worker import Worker
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.api.deps import get_job_queue, get_session_factory
from traffic_agent.api.main import app
from traffic_agent.api.rate_limit import limiter
from traffic_agent.config import CameraConfig
from traffic_agent.services.queue import ArqJobQueue, deserialize, redis_settings, serialize
from traffic_agent.settings import Settings, WorkerConfig, get_settings
from traffic_agent.vision.detector import DetectorLike
from traffic_agent.worker import WorkerSettings

pytestmark = pytest.mark.db

PASSWORD = "mot-de-passe-de-test"
SECRET = "secret-de-test-suffisamment-long-pour-hs256"


def run_worker_until_queue_empty(redis_url: str, ctx: dict[str, Any]) -> None:
    """Vrai worker arq, mêmes fonctions que la production, arrêté quand la file est vide."""
    worker = Worker(
        functions=WorkerSettings.functions,
        redis_settings=redis_settings(SecretStr(redis_url)),
        burst=True,
        handle_signals=False,
        max_jobs=WorkerSettings.max_jobs,
        job_serializer=serialize,
        job_deserializer=deserialize,
        ctx=ctx,
        poll_delay=0.05,
    )
    worker.run()


def test_envoi_traite_par_le_worker_via_redis(
    tmp_path: Path,
    redis_url: str,
    session_factory: sessionmaker[Session],
    moving_car_detector: DetectorLike,
    test_camera: CameraConfig,
    synthetic_video: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cameras = tmp_path / "cameras.yaml"
    cameras.write_text(yaml.safe_dump({"cameras": [test_camera.model_dump()]}), encoding="utf-8")
    settings = Settings(
        jwt_secret=SECRET,
        api_password=PASSWORD,
        load_model=False,
        cameras_config=str(cameras),
        upload_dir=str(tmp_path / "uploads"),
        redis_url=SecretStr(redis_url),
    )
    queue = ArqJobQueue(settings.redis_url)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    app.dependency_overrides[get_job_queue] = lambda: queue
    get_settings.cache_clear()
    limiter.reset()
    monkeypatch.setenv("TA_JWT_SECRET", SECRET)
    monkeypatch.setenv("TA_API_PASSWORD", PASSWORD)
    monkeypatch.setenv("TA_LOAD_MODEL", "false")
    try:
        with TestClient(app) as client:
            r = client.post("/api/v1/auth/token", data={"username": "admin", "password": PASSWORD})
            client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
            with synthetic_video().open("rb") as f:
                r = client.post(
                    "/api/v1/videos",
                    files={"file": ("v.avi", f, "video/x-msvideo")},
                    data={"camera_id": "test-cam"},
                )
            assert r.status_code == 202
            status_url = r.json()["status_url"]
            # Réponse immédiate : rien n'a encore été traité.
            assert client.get(status_url).json()["status"] == "pending"

            ctx = {
                "config": WorkerConfig(cameras_config=str(cameras)),
                "session_factory": session_factory,
                "detector": moving_car_detector,
            }
            if not hasattr(signal, "SIGUSR1"):
                # arq utilise SIGUSR1 à l'arrêt (handle_signals=False), absent sous Windows.
                monkeypatch.setattr(signal, "SIGUSR1", signal.SIGTERM, raising=False)
            run_worker_until_queue_empty(redis_url, ctx)

            job = client.get(status_url).json()
            assert job["status"] == "done", job["error"]
            assert job["total"] == 1
            assert list((tmp_path / "uploads").iterdir()) == []
            client.portal.call(queue.close)  # même boucle que celle qui a ouvert la connexion
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        limiter.reset()
