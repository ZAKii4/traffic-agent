"""Lecture des passages comptés, avec filtres et pagination.

Une même vidéo peut être envoyée plusieurs fois (retraitement, nouveau réglage). Par défaut, seuls
les passages du dernier job terminé de chaque vidéo (même caméra, même empreinte) sont renvoyés :
sinon les statistiques compteraient deux fois les mêmes véhicules.
"""

import csv
import io
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Select, func, literal_column, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from traffic_agent.storage.models import CrossingEvent, Job

TimeBucketKind = Literal["hour", "day"]
_BUCKET_SQL: dict[TimeBucketKind, str] = {"hour": "'hour'", "day": "'day'"}


@dataclass(frozen=True)
class EventFilters:
    camera_id: str | None = None
    line_id: str | None = None
    direction: str | None = None
    class_name: str | None = None
    start: datetime | None = None  # inclus
    end: datetime | None = None  # exclu
    job_id: uuid.UUID | None = None
    all_runs: bool = False
    limit: int = 100
    offset: int = 0

    @property
    def has_period(self) -> bool:
        return self.start is not None or self.end is not None


@dataclass(frozen=True)
class EventRow:
    event: CrossingEvent
    camera_id: str


@dataclass(frozen=True)
class EventPage:
    items: list[EventRow]
    total: int
    # Passages qui répondaient aux autres filtres mais dont l'heure réelle est inconnue :
    # exclus dès qu'une période est demandée.
    excluded_without_time: int


@dataclass(frozen=True)
class StatsFilters:
    camera_id: str | None = None
    line_id: str | None = None
    direction: str | None = None
    class_name: str | None = None
    start: datetime | None = None  # inclus
    end: datetime | None = None  # exclu
    job_id: uuid.UUID | None = None
    all_runs: bool = False
    bucket: TimeBucketKind | None = None

    @property
    def has_period(self) -> bool:
        return self.start is not None or self.end is not None


@dataclass(frozen=True)
class TimeBucket:
    bucket_start: datetime
    count: int


@dataclass(frozen=True)
class TrafficStats:
    total: int
    excluded_without_time: int
    by_class: dict[str, int]
    by_direction: dict[str, int]
    by_line: dict[str, int]
    by_camera: dict[str, int]
    series: list[TimeBucket]


def latest_done_jobs() -> Select[uuid.UUID]:
    """Identifiant du dernier job terminé par (caméra, vidéo) : DISTINCT ON de PostgreSQL."""
    return (
        select(Job.id)
        .where(Job.status == "done")
        .ext(distinct_on(Job.camera_id, Job.video_sha256))
        .order_by(Job.camera_id, Job.video_sha256, Job.finished_at.desc())
    )


def _base_query(filters: EventFilters) -> Select[CrossingEvent, str]:
    query = select(CrossingEvent, Job.camera_id).join(Job, CrossingEvent.job_id == Job.id)
    if filters.job_id is not None:
        query = query.where(CrossingEvent.job_id == filters.job_id)
    elif not filters.all_runs:
        query = query.where(CrossingEvent.job_id.in_(latest_done_jobs()))
    if filters.camera_id is not None:
        query = query.where(Job.camera_id == filters.camera_id)
    if filters.line_id is not None:
        query = query.where(CrossingEvent.line_id == filters.line_id)
    if filters.direction is not None:
        query = query.where(CrossingEvent.direction == filters.direction)
    if filters.class_name is not None:
        query = query.where(CrossingEvent.class_name == filters.class_name)
    return query


def _count(session: Session, query: Select[CrossingEvent, str]) -> int:
    return session.scalar(select(func.count()).select_from(query.subquery())) or 0


def list_events(session: Session, filters: EventFilters) -> EventPage:
    query = _base_query(filters)
    excluded = 0
    if filters.has_period:
        excluded = _count(session, query.where(CrossingEvent.occurred_at.is_(None)))
        if filters.start is not None:
            query = query.where(CrossingEvent.occurred_at >= filters.start)
        if filters.end is not None:
            query = query.where(CrossingEvent.occurred_at < filters.end)
    total = _count(session, query)
    rows = session.execute(
        query.order_by(
            CrossingEvent.occurred_at.asc().nulls_last(),
            CrossingEvent.job_id,
            CrossingEvent.video_time_s,
            CrossingEvent.id,
        )
        .limit(filters.limit)
        .offset(filters.offset)
    ).all()
    items = [EventRow(event, camera_id) for event, camera_id in rows]
    return EventPage(items=items, total=total, excluded_without_time=excluded)


def _stats_base_query(
    filters: StatsFilters,
) -> Select[str, str, str, datetime | None, str]:
    query = select(
        CrossingEvent.class_name,
        CrossingEvent.direction,
        CrossingEvent.line_id,
        CrossingEvent.occurred_at,
        Job.camera_id,
    ).join(Job, CrossingEvent.job_id == Job.id)
    if filters.job_id is not None:
        query = query.where(CrossingEvent.job_id == filters.job_id)
    elif not filters.all_runs:
        query = query.where(CrossingEvent.job_id.in_(latest_done_jobs()))
    if filters.camera_id is not None:
        query = query.where(Job.camera_id == filters.camera_id)
    if filters.line_id is not None:
        query = query.where(CrossingEvent.line_id == filters.line_id)
    if filters.direction is not None:
        query = query.where(CrossingEvent.direction == filters.direction)
    if filters.class_name is not None:
        query = query.where(CrossingEvent.class_name == filters.class_name)
    return query


def _group_counts(session: Session, col: ColumnElement[str]) -> dict[str, int]:
    rows = session.execute(select(col, func.count()).group_by(col).order_by(col)).all()
    return {str(key): int(count) for key, count in rows}


def get_traffic_stats(session: Session, filters: StatsFilters) -> TrafficStats:
    """Agrégations SQL sur les passages (dernier job terminé par vidéo par défaut)."""
    query = _stats_base_query(filters)
    excluded = 0
    if filters.has_period:
        excluded = (
            session.scalar(
                select(func.count()).select_from(
                    query.where(CrossingEvent.occurred_at.is_(None)).subquery()
                )
            )
            or 0
        )
        if filters.start is not None:
            query = query.where(CrossingEvent.occurred_at >= filters.start)
        if filters.end is not None:
            query = query.where(CrossingEvent.occurred_at < filters.end)

    sub = query.subquery()
    by_class = _group_counts(session, sub.c.class_name)
    by_direction = _group_counts(session, sub.c.direction)
    by_line = _group_counts(session, sub.c.line_id)
    by_camera = _group_counts(session, sub.c.camera_id)
    total = sum(by_class.values())

    series: list[TimeBucket] = []
    if filters.bucket is not None:
        bucket_col = func.date_trunc(
            literal_column(_BUCKET_SQL[filters.bucket]),
            sub.c.occurred_at,
            literal_column("'UTC'"),
        ).label("bucket_start")
        bucket_rows = session.execute(
            select(bucket_col, func.count())
            .where(sub.c.occurred_at.is_not(None))
            .group_by(text("bucket_start"))
            .order_by(text("bucket_start"))
        ).all()
        series = [TimeBucket(bucket_start=ts, count=int(count)) for ts, count in bucket_rows]

    return TrafficStats(
        total=total,
        excluded_without_time=excluded,
        by_class=by_class,
        by_direction=by_direction,
        by_line=by_line,
        by_camera=by_camera,
        series=series,
    )


CSV_COLUMNS = (
    "id",
    "job_id",
    "camera_id",
    "line_id",
    "direction",
    "tracker_id",
    "class_name",
    "video_time_s",
    "occurred_at",
)


def format_events_csv(rows: Iterable[EventRow]) -> str:
    """Sérialise des passages en CSV UTF-8 (horodatage UTC en ISO 8601)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        event = row.event
        occurred = (
            ""
            if event.occurred_at is None
            else event.occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
        )
        writer.writerow(
            [
                event.id,
                str(event.job_id),
                row.camera_id,
                event.line_id,
                event.direction,
                event.tracker_id,
                event.class_name,
                event.video_time_s,
                occurred,
            ]
        )
    return buffer.getvalue()
