"""Jobs : création, traitement complet, échec, résumé (vrai PostgreSQL, faux détecteur)."""

import shutil
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.config import CameraConfig
from traffic_agent.services.jobs import (
    JobFilters,
    QueueFull,
    create_job,
    get_job_summary,
    list_jobs,
    process_job,
)
from traffic_agent.storage.models import CrossingEvent, Job
from traffic_agent.vision.detector import DetectorLike
from traffic_agent.vision.pipeline import count_video

pytestmark = pytest.mark.db

SHA = "b" * 64


def new_job(factory: sessionmaker[Session], recorded_at: datetime | None = None) -> uuid.UUID:
    with factory() as session:
        return create_job(session, "test-cam", SHA, recorded_at, max_active=10).id


def test_create_job_refuse_quand_la_file_est_pleine(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        create_job(session, "test-cam", SHA, None, max_active=2)
        create_job(session, "test-cam", SHA, None, max_active=2)
        with pytest.raises(QueueFull):
            create_job(session, "test-cam", SHA, None, max_active=2)


def test_les_jobs_termines_ne_comptent_pas_dans_la_file(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        job = create_job(session, "test-cam", SHA, None, max_active=1)
        job.status = "done"
        session.commit()
        create_job(session, "test-cam", SHA, None, max_active=1)


def test_traitement_complet_meme_resultat_que_la_cli(
    session_factory: sessionmaker[Session],
    synthetic_video: Callable[..., Path],
    moving_car_detector: DetectorLike,
    test_camera: CameraConfig,
) -> None:
    video = synthetic_video()
    copy = shutil.copy(video, video.with_name("copie.avi"))
    attendus = list(count_video(str(copy), test_camera, moving_car_detector))
    assert len(attendus) == 1  # le scénario produit bien un passage

    job_id = new_job(session_factory)
    process_job(job_id, video, test_camera, moving_car_detector, session_factory, progress_every=10)

    with session_factory() as session:
        job = session.get(Job, job_id)
        assert job is not None
        assert (job.status, job.error) == ("done", None)
        assert job.frames_total == job.frames_processed == 60
        assert job.started_at is not None and job.finished_at is not None
        events = session.scalars(select(CrossingEvent).where(CrossingEvent.job_id == job_id)).all()
    assert [
        (e.line_id, e.direction, e.tracker_id, e.class_name, e.video_time_s) for e in events
    ] == [(a.line_id, a.direction, a.track_id, a.class_name, a.video_time_s) for a in attendus]
    assert events[0].occurred_at is None  # heure d'enregistrement inconnue
    assert not video.exists()  # vidéo supprimée après succès


def test_occurred_at_calcule_en_utc(
    session_factory: sessionmaker[Session],
    synthetic_video: Callable[..., Path],
    moving_car_detector: DetectorLike,
    test_camera: CameraConfig,
) -> None:
    casablanca = timezone(timedelta(hours=1))
    recorded_at = datetime(2026, 12, 22, 8, 0, tzinfo=casablanca)
    job_id = new_job(session_factory, recorded_at)
    process_job(job_id, synthetic_video(), test_camera, moving_car_detector, session_factory)
    with session_factory() as session:
        event = session.scalars(select(CrossingEvent).where(CrossingEvent.job_id == job_id)).one()
    attendu = datetime(2026, 12, 22, 7, 0, tzinfo=UTC) + timedelta(seconds=event.video_time_s)
    assert event.occurred_at == attendu


def test_echec_job_failed_avec_message_et_video_supprimee(
    session_factory: sessionmaker[Session],
    synthetic_video: Callable[..., Path],
    broken_detector: DetectorLike,
    test_camera: CameraConfig,
) -> None:
    video = synthetic_video()
    job_id = new_job(session_factory)
    process_job(job_id, video, test_camera, broken_detector, session_factory)
    with session_factory() as session:
        job = session.get(Job, job_id)
        assert job is not None
        assert job.status == "failed"
        assert job.error == "RuntimeError : détecteur en panne"
        assert job.finished_at is not None
    assert not video.exists()


def test_resume_totaux_par_ligne_sens_et_classe(
    session_factory: sessionmaker[Session],
    synthetic_video: Callable[..., Path],
    moving_car_detector: DetectorLike,
    test_camera: CameraConfig,
) -> None:
    job_id = new_job(session_factory)
    process_job(job_id, synthetic_video(), test_camera, moving_car_detector, session_factory)
    with session_factory() as session:
        summary = get_job_summary(session, job_id)
        assert get_job_summary(session, uuid.uuid4()) is None
    assert summary is not None
    assert [(t.line_id, t.direction, t.class_name, t.count) for t in summary.totals] == [
        ("milieu", "in", "car", 1)
    ]


def test_list_jobs_filtres_ordre_et_totaux(session_factory: sessionmaker[Session]) -> None:
    t0 = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
    with session_factory() as session:
        ancien = Job(
            camera_id="cam-a",
            video_sha256="a" * 64,
            status="done",
            created_at=t0,
            finished_at=t0 + timedelta(minutes=1),
        )
        ancien.events = [
            CrossingEvent(
                line_id="l1",
                direction="in",
                tracker_id=1,
                class_name="car",
                video_time_s=1.0,
            ),
            CrossingEvent(
                line_id="l1",
                direction="in",
                tracker_id=2,
                class_name="car",
                video_time_s=2.0,
            ),
        ]
        recent = Job(
            camera_id="cam-a",
            video_sha256="b" * 64,
            status="failed",
            error="erreur",
            created_at=t0 + timedelta(hours=1),
        )
        autre_cam = Job(
            camera_id="cam-b",
            video_sha256="c" * 64,
            status="done",
            created_at=t0 + timedelta(hours=2),
        )
        session.add_all([ancien, recent, autre_cam])
        session.commit()
        ids = (ancien.id, recent.id, autre_cam.id)

    with session_factory() as session:
        tous = list_jobs(session, JobFilters())
        assert tous.total == 3
        assert [s.job.id for s in tous.items] == [ids[2], ids[1], ids[0]]
        assert [(t.line_id, t.count) for t in tous.items[2].totals] == [("l1", 2)]

        par_cam = list_jobs(session, JobFilters(camera_id="cam-a", status="done"))
        assert par_cam.total == 1
        assert [s.job.id for s in par_cam.items] == [ids[0]]

        page = list_jobs(session, JobFilters(limit=1, offset=1))
        assert page.total == 3
        assert [s.job.id for s in page.items] == [ids[1]]

        vide = list_jobs(session, JobFilters(camera_id="inconnue"))
        assert vide.total == 0
        assert vide.items == []
