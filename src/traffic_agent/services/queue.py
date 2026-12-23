"""File des jobs (Redis + arq) : format des messages et mise en file côté API.

Les messages sont en JSON (et non en pickle, le choix par défaut d'arq) : lire un pickle venu
de Redis pourrait exécuter du code.
"""

import dataclasses
import json
import uuid
from pathlib import Path
from typing import Any, Protocol

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings
from pydantic import SecretStr

PROCESS_VIDEO_JOB = "process_video_job"


class JobQueue(Protocol):
    async def enqueue(self, job_id: uuid.UUID, video_path: Path, camera_id: str) -> None: ...

    async def ping(self) -> None: ...


def serialize(message: dict[str, Any]) -> bytes:
    return json.dumps(message).encode()


def deserialize(data: bytes) -> dict[str, Any]:
    message: dict[str, Any] = json.loads(data)
    return message


def redis_settings(url: SecretStr) -> RedisSettings:
    return RedisSettings.from_dsn(url.get_secret_value())


class ArqJobQueue:
    """Met les jobs en file pour le worker ; connexion ouverte au premier envoi.

    L'API démarre donc même si Redis est arrêté : seul l'envoi de vidéos échoue (503).
    """

    def __init__(self, url: SecretStr) -> None:
        # Pas de nouvelles tentatives côté API : mieux vaut un 503 rapide qu'une requête bloquée.
        self._settings = dataclasses.replace(redis_settings(url), conn_retries=0, conn_timeout=2)
        self._pool: ArqRedis | None = None

    async def _get_pool(self) -> ArqRedis:
        if self._pool is None:
            self._pool = await create_pool(
                self._settings, job_serializer=serialize, job_deserializer=deserialize
            )
        return self._pool

    async def ping(self) -> None:
        """Lève une exception si Redis ne répond pas (route /ready)."""
        pool = await self._get_pool()
        await pool.ping()

    async def enqueue(self, job_id: uuid.UUID, video_path: Path, camera_id: str) -> None:
        pool = await self._get_pool()
        await pool.enqueue_job(
            PROCESS_VIDEO_JOB, str(job_id), str(video_path), camera_id, _job_id=str(job_id)
        )

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None
