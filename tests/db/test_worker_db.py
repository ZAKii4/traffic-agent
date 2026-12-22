"""Tâche du worker et reprise après arrêt brutal (vrai PostgreSQL, faux détecteur, sans Redis)."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.config import CameraConfig
from traffic_agent.services.jobs import create_job, fail_interrupted_jobs
from traffic_agent.settings import WorkerConfig
from traffic_agent.storage.models import Job
from traffic_agent.vision.detector import DetectorLike
from traffic_agent.worker import process_video_job

pytestmark = pytest.mark.db


@pytest.fixture
def ctx(
    tmp_path: Path,
    session_factory: sessionmaker[Session],
    moving_car_detector: DetectorLike,
    test_camera: CameraConfig,
) -> dict[str, Any]:
    cameras = tmp_path / "cameras.yaml"
    cameras.write_text(yaml.safe_dump({"cameras": [test_camera.model_dump()]}), encoding="utf-8")
    return {
        "config": WorkerConfig(cameras_config=str(cameras)),
        "session_factory": session_factory,
        "detector": moving_car_detector,
    }


def new_job(factory: sessionmaker[Session]) -> str:
    with factory() as session:
        return str(create_job(session, "test-cam", "d" * 64, None, max_active=10).id)


def statut(factory: sessionmaker[Session], job_id: str) -> tuple[str, str | None]:
    with factory() as session:
        job = session.get(Job, job_id)
        assert job is not None
        return job.status, job.error


def test_la_tache_traite_la_video(
    ctx: dict[str, Any], synthetic_video: Callable[..., Path]
) -> None:
    video = synthetic_video()
    job_id = new_job(ctx["session_factory"])
    asyncio.run(process_video_job(ctx, job_id, str(video), "test-cam"))
    assert statut(ctx["session_factory"], job_id) == ("done", None)
    assert not video.exists()


def test_camera_disparue_job_failed_et_video_supprimee(
    ctx: dict[str, Any], synthetic_video: Callable[..., Path]
) -> None:
    video = synthetic_video()
    job_id = new_job(ctx["session_factory"])
    asyncio.run(process_video_job(ctx, job_id, str(video), "retiree"))
    status, error = statut(ctx["session_factory"], job_id)
    assert status == "failed"
    assert error is not None and error.startswith("Caméra : ")
    assert not video.exists()


def test_jobs_interrompus_passes_a_failed_et_leur_video_supprimee(
    session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    with session_factory() as session:
        jobs = {
            s: Job(camera_id="c", video_sha256="e" * 64, status=s)
            for s in ("pending", "running", "done")
        }
        session.add_all(jobs.values())
        session.commit()
        ids = {s: j.id for s, j in jobs.items()}
    videos = {s: tmp_path / f"{ids[s]}.mp4" for s in ("pending", "running")}
    for video in videos.values():
        video.write_bytes(b"video")

    assert fail_interrupted_jobs(session_factory, tmp_path) == 1

    assert statut(session_factory, str(ids["running"]))[0] == "failed"
    assert not videos["running"].exists()  # donnée personnelle : pas de vidéo orpheline
    assert statut(session_factory, str(ids["pending"]))[0] == "pending"  # reste en file Redis
    assert videos["pending"].exists()
    assert statut(session_factory, str(ids["done"]))[0] == "done"
