"""Agrégations statistiques sur les passages (vrai PostgreSQL)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.services.events import StatsFilters, get_traffic_stats
from traffic_agent.storage.models import CrossingEvent, Job

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 22, 7, 0, tzinfo=UTC)


def add_job(
    factory: sessionmaker[Session],
    sha: str = "a",
    camera_id: str = "cam-a",
    finished_at: datetime = T0,
    recorded_at: datetime | None = None,
    events: tuple[tuple[str, str, str, float], ...] = (("l1", "in", "car", 1.0),),
) -> uuid.UUID:
    with factory() as session:
        job = Job(
            camera_id=camera_id,
            video_sha256=sha * 64,
            status="done",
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


def test_stats_agregations_et_deduplication(session_factory: sessionmaker[Session]) -> None:
    add_job(session_factory, finished_at=T0, events=(("l1", "in", "car", 1.0),))
    add_job(
        session_factory,
        finished_at=T0 + timedelta(hours=1),
        events=(
            ("l1", "in", "car", 1.0),
            ("l1", "in", "truck", 2.0),
            ("l2", "out", "car", 3.0),
        ),
    )
    add_job(session_factory, sha="b", camera_id="cam-b", events=(("l1", "in", "motorcycle", 1.0),))

    with session_factory() as session:
        stats = get_traffic_stats(session, StatsFilters())
        tous = get_traffic_stats(session, StatsFilters(all_runs=True))

    assert stats.total == 4
    assert stats.by_class == {"car": 2, "motorcycle": 1, "truck": 1}
    assert stats.by_direction == {"in": 3, "out": 1}
    assert stats.by_line == {"l1": 3, "l2": 1}
    assert stats.by_camera == {"cam-a": 3, "cam-b": 1}
    assert stats.series == []
    assert tous.total == 5


def test_stats_serie_horaire_et_journaliere_utc(session_factory: sessionmaker[Session]) -> None:
    add_job(
        session_factory,
        recorded_at=T0,
        events=(
            ("l1", "in", "car", 60.0),  # 07:01 UTC
            ("l1", "in", "car", 120.0),  # 07:02 UTC
            ("l1", "in", "truck", 3700.0),  # 08:01 UTC
        ),
    )
    add_job(session_factory, sha="b", recorded_at=None)  # sans heure

    with session_factory() as session:
        horaire = get_traffic_stats(
            session,
            StatsFilters(start=T0, end=T0 + timedelta(hours=2), bucket="hour"),
        )
        journalier = get_traffic_stats(session, StatsFilters(bucket="day"))

    assert horaire.total == 3
    assert horaire.excluded_without_time == 1
    assert [(b.bucket_start, b.count) for b in horaire.series] == [
        (T0, 2),
        (T0 + timedelta(hours=1), 1),
    ]
    assert journalier.total == 4
    assert [(b.bucket_start, b.count) for b in journalier.series] == [
        (datetime(2026, 12, 22, 0, 0, tzinfo=UTC), 3),
    ]
