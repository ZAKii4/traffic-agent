"""Worker arq : traite les vidéos mises en file par l'API.

Lancement : `make worker` (`uv run arq traffic_agent.worker.WorkerSettings`).
Le modèle est chargé une seule fois, au démarrage ; un seul traitement à la fois.
Les messages sont sérialisés en JSON (et non en pickle, le choix par défaut d'arq) : lire un
pickle venu de Redis pourrait exécuter du code.
"""

import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

import structlog
from arq import func
from arq.connections import RedisSettings
from pydantic import SecretStr

from traffic_agent.config import load_config
from traffic_agent.logs import configure_logging
from traffic_agent.services.jobs import fail_interrupted_jobs, fail_job, process_job
from traffic_agent.settings import WorkerConfig
from traffic_agent.storage.db import build_engine, build_session_factory

PROCESS_VIDEO_JOB = "process_video_job"

log = structlog.get_logger(__name__)


def serialize(message: dict[str, Any]) -> bytes:
    return json.dumps(message).encode()


def deserialize(data: bytes) -> dict[str, Any]:
    message: dict[str, Any] = json.loads(data)
    return message


def redis_settings(url: SecretStr) -> RedisSettings:
    return RedisSettings.from_dsn(url.get_secret_value())


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    config = WorkerConfig()
    from traffic_agent.vision.detector import build_detector

    engine = build_engine(config.database_url)
    ctx["config"] = config
    ctx["engine"] = engine
    ctx["session_factory"] = build_session_factory(engine)
    ctx["detector"] = await asyncio.to_thread(build_detector, config)
    interrupted = await asyncio.to_thread(fail_interrupted_jobs, ctx["session_factory"])
    log.info("worker_pret", jobs_interrompus=interrupted)


async def shutdown(ctx: dict[str, Any]) -> None:
    ctx["engine"].dispose()


async def process_video_job(
    ctx: dict[str, Any], job_id: str, video_path: str, camera_id: str
) -> None:
    """Tâche arq : retrouve la caméra puis lance le traitement hors de la boucle asyncio."""
    config: WorkerConfig = ctx["config"]
    job_uuid, path = uuid.UUID(job_id), Path(video_path)
    try:
        camera = load_config(config.cameras_config).camera(camera_id)
    except Exception as exc:  # caméra retirée de la configuration depuis l'envoi
        await asyncio.to_thread(fail_job, ctx["session_factory"], job_uuid, f"Caméra : {exc}")
        path.unlink(missing_ok=True)
        return
    await asyncio.to_thread(
        process_job, job_uuid, path, camera, ctx["detector"], ctx["session_factory"]
    )


_config = WorkerConfig()


class WorkerSettings:
    """Réglages lus par la commande `arq`."""

    functions = [
        func(
            process_video_job,  # type: ignore[arg-type]
            name=PROCESS_VIDEO_JOB,
            max_tries=1,  # pas de relance automatique d'un traitement coûteux
            timeout=_config.max_video_seconds * 10,
        )
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = redis_settings(_config.redis_url)
    max_jobs = 1
    job_serializer = serialize
    job_deserializer = deserialize
