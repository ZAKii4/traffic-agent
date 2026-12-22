"""Lecture des passages comptés, avec filtres et pagination.

Une même vidéo peut être envoyée plusieurs fois (retraitement, nouveau réglage). Par défaut, seuls
les passages du dernier job terminé de chaque vidéo (même caméra, même empreinte) sont renvoyés :
sinon les statistiques compteraient deux fois les mêmes véhicules.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from traffic_agent.storage.models import CrossingEvent, Job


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


def latest_done_jobs() -> Select[tuple[uuid.UUID]]:
    """Identifiant du dernier job terminé par (caméra, vidéo) : DISTINCT ON de PostgreSQL."""
    return (
        select(Job.id)
        .where(Job.status == "done")
        .ext(distinct_on(Job.camera_id, Job.video_sha256))
        .order_by(Job.camera_id, Job.video_sha256, Job.finished_at.desc())
    )


def _base_query(filters: EventFilters) -> Select[tuple[CrossingEvent, str]]:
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


def _count(session: Session, query: Select[tuple[CrossingEvent, str]]) -> int:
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
