"""Jobs de traitement vidéo : création, exécution en arrière-plan, résumé.

Le traitement appelle `count_video`, exactement comme la commande `traffic-agent count` :
la CLI et l'API produisent les mêmes passages pour la même vidéo.
"""

import math
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
import supervision as sv
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.config import CameraConfig
from traffic_agent.rules import evaluate_rules
from traffic_agent.storage.models import CrossingEvent, Incident, Job
from traffic_agent.vision.detector import DetectorLike
from traffic_agent.vision.pipeline import count_video

ACTIVE_STATUSES = ("pending", "running")
MAX_ERROR_CHARS = 2000

log = structlog.get_logger(__name__)


class QueueFull(Exception):
    """Trop de jobs en attente ou en cours."""


@dataclass(frozen=True)
class LineTotal:
    line_id: str
    direction: str
    class_name: str
    count: int


@dataclass(frozen=True)
class JobSummary:
    job: Job
    totals: list[LineTotal]


@dataclass(frozen=True)
class JobFilters:
    camera_id: str | None = None
    status: str | None = None
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class JobPage:
    items: list[JobSummary]
    total: int


def create_job(
    session: Session,
    camera_id: str,
    video_sha256: str,
    recorded_at: datetime | None,
    max_active: int,
) -> Job:
    """Crée un job `pending`, ou lève QueueFull si `max_active` jobs sont déjà actifs."""
    active = session.scalar(
        select(func.count()).select_from(Job).where(Job.status.in_(ACTIVE_STATUSES))
    )
    if (active or 0) >= max_active:
        raise QueueFull
    job = Job(camera_id=camera_id, video_sha256=video_sha256, recorded_at=recorded_at)
    session.add(job)
    session.commit()
    return job


def occurred_at(recorded_at: datetime | None, video_time_s: float) -> datetime | None:
    """Heure réelle du passage, en UTC ; inconnue si l'heure d'enregistrement l'est."""
    if recorded_at is None:
        return None
    return (recorded_at + timedelta(seconds=video_time_s)).astimezone(UTC)


def process_job(
    job_id: uuid.UUID,
    video_path: Path,
    camera: CameraConfig,
    detector: DetectorLike,
    session_factory: sessionmaker[Session],
    progress_every: int = 25,
) -> None:
    """Traite la vidéo du job ; passe le job à `done` ou `failed`, puis supprime la vidéo.

    Appelé par le worker, un job à la fois (`max_jobs=1`) : le détecteur n'est pas partagé
    entre plusieurs traitements simultanés.
    """
    try:
        _run(job_id, video_path, camera, detector, session_factory, progress_every)
    except Exception as exc:
        log.exception("job_echoue", job_id=str(job_id))
        fail_job(session_factory, job_id, f"{type(exc).__name__} : {exc}")
    finally:
        video_path.unlink(missing_ok=True)


def fail_job(session_factory: sessionmaker[Session], job_id: uuid.UUID, error: str) -> None:
    """Passe le job à `failed` avec un message lisible par l'utilisateur."""
    with session_factory() as session:
        job = session.get(Job, job_id)
        if job is not None:
            job.status = "failed"
            job.error = error[:MAX_ERROR_CHARS]
            job.finished_at = datetime.now(UTC)
            session.commit()


def fail_interrupted_jobs(session_factory: sessionmaker[Session], upload_dir: Path) -> int:
    """Au démarrage du worker : les jobs restés `running` ont été interrompus (arrêt brutal).

    Ils passent à `failed` et leur vidéo (`<job_id>.<ext>`, voir job_video_path) est supprimée :
    le processus arrêté n'a pas pu le faire. Suppose un seul worker : avec plusieurs workers,
    il faudrait savoir lequel traitait le job.
    """
    with session_factory() as session:
        jobs = session.scalars(select(Job).where(Job.status == "running")).all()
        for job in jobs:
            job.status = "failed"
            job.error = "Traitement interrompu (arrêt du worker). Renvoyez la vidéo."
            job.finished_at = datetime.now(UTC)
            for video in upload_dir.glob(f"{job.id}.*"):
                video.unlink(missing_ok=True)
        session.commit()
        return len(jobs)


def job_video_path(upload_dir: Path, job_id: uuid.UUID, suffix: str) -> Path:
    """Chemin de la vidéo d'un job : son nom permet de la retrouver si le worker s'arrête."""
    return upload_dir / f"{job_id}{suffix}"


def _run(
    job_id: uuid.UUID,
    video_path: Path,
    camera: CameraConfig,
    detector: DetectorLike,
    session_factory: sessionmaker[Session],
    progress_every: int,
) -> None:
    info = sv.VideoInfo.from_video_path(str(video_path))
    with session_factory() as session:
        job = session.get(Job, job_id)
        if job is None:
            raise LookupError(f"Job {job_id} introuvable")
        job.status = "running"
        job.started_at = datetime.now(UTC)
        job.frames_total = math.ceil((info.total_frames or 0) / camera.stride)
        recorded_at = job.recorded_at
        session.commit()
    log.info("job_demarre", job_id=str(job_id), frames_total=job.frames_total)

    def save_progress(processed: int) -> None:
        if processed % progress_every == 0:
            with session_factory() as progress_session:
                progress_job = progress_session.get(Job, job_id)
                if progress_job is not None:
                    progress_job.frames_processed = processed
                    progress_session.commit()

    processed = 0

    def on_frame(n: int) -> None:
        nonlocal processed
        processed = n
        save_progress(n)

    raw_events = list(count_video(str(video_path), camera, detector, on_frame=on_frame))
    video_duration_s = info.total_frames / info.fps if info.total_frames and info.fps else None
    detected_incidents = evaluate_rules(raw_events, camera, video_duration_s=video_duration_s)
    events = [
        CrossingEvent(
            line_id=event.line_id,
            direction=event.direction,
            tracker_id=event.track_id,
            class_name=event.class_name,
            video_time_s=event.video_time_s,
            occurred_at=occurred_at(recorded_at, event.video_time_s),
        )
        for event in raw_events
    ]
    incidents = [
        Incident(
            camera_id=camera.id,
            rule_type=inc.rule_type,
            severity=inc.severity,
            video_time_s=inc.video_time_s,
            occurred_at=occurred_at(recorded_at, inc.video_time_s),
            summary=inc.summary,
            details=inc.details,
        )
        for inc in detected_incidents
    ]
    with session_factory() as session:
        job = session.get(Job, job_id)
        if job is None:
            raise LookupError(f"Job {job_id} introuvable")
        job.events.extend(events)
        job.incidents.extend(incidents)
        job.frames_processed = processed
        job.status = "done"
        job.finished_at = datetime.now(UTC)
        session.commit()
    log.info("job_termine", job_id=str(job_id), events=len(events), incidents=len(incidents))


def get_job_summary(session: Session, job_id: uuid.UUID) -> JobSummary | None:
    """Le job et ses totaux par ligne, sens et classe ; None s'il n'existe pas."""
    job = session.get(Job, job_id)
    if job is None:
        return None
    rows = session.execute(
        select(
            CrossingEvent.line_id,
            CrossingEvent.direction,
            CrossingEvent.class_name,
            func.count(),
        )
        .where(CrossingEvent.job_id == job_id)
        .group_by(CrossingEvent.line_id, CrossingEvent.direction, CrossingEvent.class_name)
        .order_by(CrossingEvent.line_id, CrossingEvent.direction, CrossingEvent.class_name)
    ).all()
    return JobSummary(job, [LineTotal(*row) for row in rows])


def list_jobs(session: Session, filters: JobFilters) -> JobPage:
    """Liste paginée des jobs (du plus récent au plus ancien), avec leurs totaux agrégés."""
    query = select(Job)
    if filters.camera_id is not None:
        query = query.where(Job.camera_id == filters.camera_id)
    if filters.status is not None:
        query = query.where(Job.status == filters.status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    jobs = list(
        session.scalars(
            query.order_by(Job.created_at.desc(), Job.id.desc())
            .limit(filters.limit)
            .offset(filters.offset)
        ).all()
    )
    if not jobs:
        return JobPage(items=[], total=total)
    job_ids = [job.id for job in jobs]
    rows = session.execute(
        select(
            CrossingEvent.job_id,
            CrossingEvent.line_id,
            CrossingEvent.direction,
            CrossingEvent.class_name,
            func.count(),
        )
        .where(CrossingEvent.job_id.in_(job_ids))
        .group_by(
            CrossingEvent.job_id,
            CrossingEvent.line_id,
            CrossingEvent.direction,
            CrossingEvent.class_name,
        )
        .order_by(
            CrossingEvent.job_id,
            CrossingEvent.line_id,
            CrossingEvent.direction,
            CrossingEvent.class_name,
        )
    ).all()
    totals_by_job: dict[uuid.UUID, list[LineTotal]] = defaultdict(list)
    for job_id, line_id, direction, class_name, count in rows:
        totals_by_job[job_id].append(LineTotal(line_id, direction, class_name, int(count)))
    items = [JobSummary(job, totals_by_job.get(job.id, [])) for job in jobs]
    return JobPage(items=items, total=total)
