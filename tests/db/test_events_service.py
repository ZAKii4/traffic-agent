"""Lecture des passages : dernier job par vidéo, filtres, période, pagination (vrai PostgreSQL)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.services.events import EventFilters, list_events
from traffic_agent.storage.models import CrossingEvent, Job

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 22, 7, 0, tzinfo=UTC)


def add_job(
    factory: sessionmaker[Session],
    sha: str = "a",
    camera_id: str = "cam-a",
    status: str = "done",
    finished_at: datetime | None = T0,
    recorded_at: datetime | None = None,
    events: tuple[tuple[str, str, str, float], ...] = (("l1", "in", "car", 1.0),),
) -> uuid.UUID:
    """Ajoute un job et ses passages (ligne, sens, classe, temps vidéo)."""
    with factory() as session:
        job = Job(
            camera_id=camera_id,
            video_sha256=sha * 64,
            status=status,
            finished_at=finished_at,
            recorded_at=recorded_at,
        )
        job.events = [
            CrossingEvent(
                line_id=line,
                direction=direction,
                tracker_id=i,
                class_name=cls,
                video_time_s=t,
                occurred_at=None if recorded_at is None else recorded_at + timedelta(seconds=t),
            )
            for i, (line, direction, cls, t) in enumerate(events)
        ]
        session.add(job)
        session.commit()
        return job.id


def run(factory: sessionmaker[Session], **filters: object):  # type: ignore[no-untyped-def]
    with factory() as session:
        return list_events(session, EventFilters(**filters))  # type: ignore[arg-type]


def test_par_defaut_seul_le_dernier_job_termine_de_chaque_video(
    session_factory: sessionmaker[Session],
) -> None:
    ancien = add_job(session_factory, finished_at=T0)
    recent = add_job(session_factory, finished_at=T0 + timedelta(hours=1))
    autre_video = add_job(session_factory, sha="b")
    # Un job en échec n'a jamais de passages (ils ne sont enregistrés qu'en cas de succès).
    add_job(session_factory, status="failed", finished_at=T0 + timedelta(hours=2), events=())
    page = run(session_factory)
    assert {row.event.job_id for row in page.items} == {recent, autre_video}
    assert page.total == 2
    tous = run(session_factory, all_runs=True)
    assert {row.event.job_id for row in tous.items} == {ancien, recent, autre_video}


def test_meme_video_sur_deux_cameras_deux_series(session_factory: sessionmaker[Session]) -> None:
    add_job(session_factory, camera_id="cam-a")
    add_job(session_factory, camera_id="cam-b")
    assert run(session_factory).total == 2


def test_job_id_renvoie_ce_job_meme_ancien(session_factory: sessionmaker[Session]) -> None:
    ancien = add_job(session_factory, finished_at=T0)
    add_job(session_factory, finished_at=T0 + timedelta(hours=1))
    page = run(session_factory, job_id=ancien)
    assert [row.event.job_id for row in page.items] == [ancien]


def test_filtres_ligne_sens_classe_camera(session_factory: sessionmaker[Session]) -> None:
    add_job(
        session_factory,
        events=(
            ("l1", "in", "car", 1.0),
            ("l1", "out", "car", 2.0),
            ("l2", "in", "truck", 3.0),
        ),
    )
    add_job(session_factory, sha="b", camera_id="cam-b")
    assert run(session_factory, line_id="l1").total == 3  # cam-a : 2, cam-b : 1
    assert run(session_factory, line_id="l1", camera_id="cam-a").total == 2
    assert run(session_factory, direction="out").total == 1
    page = run(session_factory, class_name="truck")
    assert [(r.camera_id, r.event.line_id) for r in page.items] == [("cam-a", "l2")]


def test_periode_sur_l_heure_reelle_et_passages_sans_heure_signales(
    session_factory: sessionmaker[Session],
) -> None:
    add_job(
        session_factory,
        recorded_at=T0,
        events=(("l1", "in", "car", 10.0), ("l1", "in", "car", 3600.0)),
    )
    add_job(session_factory, sha="b", recorded_at=None)  # heure inconnue
    page = run(session_factory, start=T0, end=T0 + timedelta(minutes=30))
    assert [r.event.occurred_at for r in page.items] == [T0 + timedelta(seconds=10)]
    assert page.excluded_without_time == 1
    assert run(session_factory, start=T0 + timedelta(hours=1)).total == 1  # début inclus
    assert run(session_factory, end=T0 + timedelta(hours=1)).total == 1  # fin exclue
    assert run(session_factory).excluded_without_time == 0  # sans période : rien d'exclu


def test_pagination_et_ordre_stable(session_factory: sessionmaker[Session]) -> None:
    add_job(
        session_factory,
        recorded_at=T0,
        events=tuple(("l1", "in", "car", float(t)) for t in (5, 1, 4, 2, 3)),
    )
    add_job(session_factory, sha="b", events=(("l1", "in", "car", 0.5),))  # sans heure : à la fin
    pages = [run(session_factory, limit=2, offset=o) for o in (0, 2, 4)]
    temps = [r.event.video_time_s for p in pages for r in p.items]
    assert temps == [1, 2, 3, 4, 5, 0.5]
    assert all(p.total == 6 for p in pages)
