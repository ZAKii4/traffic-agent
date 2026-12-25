"""Envoi de vidéos (mises en file pour le worker) et suivi des jobs.

Les routes valident, délèguent aux services et renvoient un schéma : aucune logique métier ici.
"""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

import structlog
from fastapi import APIRouter, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.api.deps import JobQueueDep, SessionFactoryDep, SettingsDep, UserDep
from traffic_agent.api.errors import problem_responses
from traffic_agent.api.schemas import (
    JobOut,
    JobPageOut,
    JobProgress,
    LineTotalOut,
    VideoAccepted,
)
from traffic_agent.config import load_config
from traffic_agent.services.jobs import (
    JobFilters,
    JobSummary,
    QueueFull,
    create_job,
    fail_job,
    get_job_summary,
    job_video_path,
    list_jobs,
)
from traffic_agent.services.videos import InvalidVideo, VideoTooLarge, probe_video, save_upload

VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "video/x-msvideo": ".avi",
}
FUTURE_TOLERANCE = timedelta(minutes=5)
RETRY_AFTER_S = 30

log = structlog.get_logger(__name__)

videos_router = APIRouter(prefix="/api/v1/videos", tags=["vidéos"])
jobs_router = APIRouter(prefix="/api/v1/jobs", tags=["vidéos"])


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)


@videos_router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=VideoAccepted,
    summary="Envoyer une vidéo à compter (traitée par le worker)",
    responses=problem_responses(401, 413, 415, 422, 503),
)
async def upload_video(
    user: UserDep,  # en premier : un anonyme reçoit 401 avant toute autre vérification
    file: UploadFile,
    camera_id: Annotated[str, Form(description="Identifiant de caméra (configs/cameras.yaml)")],
    settings: SettingsDep,
    sessions: SessionFactoryDep,
    queue: JobQueueDep,
    response: Response,
    recorded_at: Annotated[
        datetime | None,
        Form(description="Début de l'enregistrement, avec fuseau (ex. 2026-12-22T08:00:00+01:00)"),
    ] = None,
) -> VideoAccepted:
    suffix = VIDEO_TYPES.get(file.content_type or "")
    if suffix is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Formats acceptés : MP4, MOV, MKV, AVI"
        )
    try:
        camera = load_config(settings.cameras_config).camera(camera_id)
    except KeyError as exc:
        raise _unprocessable(f"Caméra inconnue : « {camera_id} »") from exc
    if recorded_at is not None:
        if recorded_at.tzinfo is None:
            raise _unprocessable("recorded_at doit préciser le fuseau (ex. +01:00 ou Z)")
        if recorded_at > datetime.now(UTC) + FUTURE_TOLERANCE:
            raise _unprocessable("recorded_at est dans le futur")

    try:
        stored = await save_upload(
            file, Path(settings.upload_dir), int(settings.max_video_mb * 1024 * 1024), suffix
        )
    except VideoTooLarge as exc:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"Vidéo trop lourde ({settings.max_video_mb:g} Mo maximum)",
        ) from exc

    try:
        info = await run_in_threadpool(probe_video, stored.path)
        if info.duration_s > settings.max_video_seconds:
            raise _unprocessable(
                f"Vidéo trop longue ({info.duration_s:.0f} s, "
                f"{settings.max_video_seconds:g} s maximum)"
            )
        job_id = await run_in_threadpool(
            _create_job, sessions, camera_id, stored.sha256, recorded_at, settings.max_active_jobs
        )
    except InvalidVideo as exc:
        stored.path.unlink(missing_ok=True)
        raise _unprocessable("Vidéo illisible") from exc
    except QueueFull as exc:
        stored.path.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Trop de vidéos en cours de traitement. Réessayez plus tard.",
            headers={"Retry-After": str(RETRY_AFTER_S)},
        ) from exc
    except BaseException:
        stored.path.unlink(missing_ok=True)
        raise

    video_path = job_video_path(Path(settings.upload_dir), job_id, suffix)
    stored.path.rename(video_path)

    try:
        await queue.enqueue(job_id, video_path, camera.id)
    except Exception as exc:  # Redis injoignable : le job ne sera jamais traité
        log.exception("mise_en_file_impossible", job_id=str(job_id))
        await run_in_threadpool(fail_job, sessions, job_id, "File de traitement indisponible")
        video_path.unlink(missing_ok=True)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "File de traitement indisponible. Réessayez plus tard.",
            headers={"Retry-After": str(RETRY_AFTER_S)},
        ) from exc
    status_url = f"/api/v1/jobs/{job_id}"
    response.headers["Location"] = status_url
    return VideoAccepted(job_id=job_id, status="pending", status_url=status_url)


def _create_job(
    sessions: sessionmaker[Session],
    camera_id: str,
    sha256: str,
    recorded_at: datetime | None,
    max_active: int,
) -> uuid.UUID:
    with sessions() as session:
        return create_job(session, camera_id, sha256, recorded_at, max_active).id


@jobs_router.get(
    "",
    response_model=JobPageOut,
    summary="Lister les jobs de traitement (du plus récent au plus ancien)",
    responses=problem_responses(401, 422),
)
def get_jobs(
    user: UserDep,
    sessions: SessionFactoryDep,
    camera_id: str | None = None,
    job_status: Annotated[
        Literal["pending", "running", "done", "failed"] | None,
        Query(alias="status", description="Filtrer par statut du job"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobPageOut:
    filters = JobFilters(camera_id=camera_id, status=job_status, limit=limit, offset=offset)
    with sessions() as session:
        page = list_jobs(session, filters)
    return JobPageOut(
        items=[_job_out(summary) for summary in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@jobs_router.get(
    "/{job_id}",
    response_model=JobOut,
    summary="Suivre un job : statut, progression, totaux",
    responses=problem_responses(401, 404, 422),
)
def get_job(user: UserDep, job_id: uuid.UUID, sessions: SessionFactoryDep) -> JobOut:
    with sessions() as session:
        summary = get_job_summary(session, job_id)
    if summary is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job introuvable")
    return _job_out(summary)


def _job_out(summary: JobSummary) -> JobOut:
    job = summary.job
    percent = None
    if job.frames_total:
        percent = round(100 * job.frames_processed / job.frames_total, 1)
    totals = [LineTotalOut(**vars(t)) for t in summary.totals]
    return JobOut(
        id=job.id,
        camera_id=job.camera_id,
        status=job.status,
        video_sha256=job.video_sha256,
        recorded_at=job.recorded_at,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        progress=JobProgress(
            frames_processed=job.frames_processed, frames_total=job.frames_total, percent=percent
        ),
        error=job.error,
        total=sum(t.count for t in totals),
        totals=totals,
    )
