"""Tables jobs et crossing_events sur un vrai PostgreSQL."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from traffic_agent.storage.models import CrossingEvent, Job

pytestmark = pytest.mark.db

SHA = "a" * 64


def nouveau_job(**valeurs: object) -> Job:
    return Job(**{"camera_id": "demo-autoroute", "video_sha256": SHA, **valeurs})


def test_un_job_recoit_un_identifiant_et_le_statut_pending(session: Session) -> None:
    job = nouveau_job()
    session.add(job)
    session.flush()
    session.refresh(job)
    assert isinstance(job.id, uuid.UUID)
    assert job.status == "pending"
    assert job.frames_processed == 0
    assert job.created_at.tzinfo is not None


def test_un_statut_inconnu_est_refuse(session: Session) -> None:
    session.add(nouveau_job(status="perdu"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_une_empreinte_mal_formee_est_refusee(session: Session) -> None:
    session.add(nouveau_job(video_sha256="pas-un-sha256"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_les_passages_sont_rattaches_au_job(session: Session) -> None:
    job = nouveau_job(recorded_at=datetime(2026, 12, 22, 8, 0, tzinfo=UTC))
    job.events = [
        CrossingEvent(
            line_id="vers_camera",
            direction="in",
            tracker_id=1,
            class_name="car",
            video_time_s=1.2,
            occurred_at=datetime(2026, 12, 22, 8, 0, 1, 200000, tzinfo=UTC),
        ),
        CrossingEvent(
            line_id="s_eloigne", direction="out", tracker_id=0, class_name="car", video_time_s=2.9
        ),
    ]
    session.add(job)
    session.flush()
    lignes = session.scalars(select(CrossingEvent).order_by(CrossingEvent.video_time_s)).all()
    assert [(e.line_id, e.direction) for e in lignes] == [
        ("vers_camera", "in"),
        ("s_eloigne", "out"),
    ]
    assert lignes[1].occurred_at is None  # heure d'enregistrement inconnue
    assert all(e.job_id == job.id for e in lignes)


def test_un_sens_inconnu_est_refuse(session: Session) -> None:
    job = nouveau_job()
    job.events = [
        CrossingEvent(line_id="l", direction="up", tracker_id=1, class_name="car", video_time_s=0)
    ]
    session.add(job)
    with pytest.raises(IntegrityError):
        session.flush()


def test_un_passage_sans_job_existant_est_refuse(session: Session) -> None:
    session.add(
        CrossingEvent(
            job_id=uuid.uuid4(),
            line_id="l",
            direction="in",
            tracker_id=1,
            class_name="car",
            video_time_s=0,
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()


def test_supprimer_un_job_supprime_ses_passages(session: Session) -> None:
    job = nouveau_job()
    job.events = [
        CrossingEvent(line_id="l", direction="in", tracker_id=1, class_name="car", video_time_s=0)
    ]
    session.add(job)
    session.flush()
    session.delete(job)
    session.flush()
    assert session.scalars(select(CrossingEvent)).all() == []


def test_index_de_recherche_du_dernier_job(engine: Engine) -> None:
    index = {i["name"]: i for i in inspect(engine).get_indexes("jobs")}
    ix = index["ix_jobs_camera_sha_finished"]
    assert ix["column_names"] == ["camera_id", "video_sha256", "finished_at"]
    assert ix["column_sorting"] == {"finished_at": ("desc",)}  # dernier job terminé en premier
