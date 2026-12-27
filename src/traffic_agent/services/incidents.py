"""Lecture des incidents détectés par le moteur de règles (filtres et pagination)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from traffic_agent.services.events import latest_done_jobs
from traffic_agent.storage.models import Incident


@dataclass(frozen=True)
class IncidentFilters:
    camera_id: str | None = None
    rule_type: str | None = None
    severity: str | None = None
    vlm_status: str | None = None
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
class IncidentPage:
    items: list[Incident]
    total: int
    excluded_without_time: int


def _base_query(filters: IncidentFilters) -> Select[Incident]:
    query = select(Incident)
    if filters.job_id is not None:
        query = query.where(Incident.job_id == filters.job_id)
    elif not filters.all_runs:
        query = query.where(Incident.job_id.in_(latest_done_jobs()))
    if filters.camera_id is not None:
        query = query.where(Incident.camera_id == filters.camera_id)
    if filters.rule_type is not None:
        query = query.where(Incident.rule_type == filters.rule_type)
    if filters.severity is not None:
        query = query.where(Incident.severity == filters.severity)
    if filters.vlm_status is not None:
        query = query.where(Incident.vlm_status == filters.vlm_status)
    return query


def _count(session: Session, query: Select[Incident]) -> int:
    return session.scalar(select(func.count()).select_from(query.subquery())) or 0


def list_incidents(session: Session, filters: IncidentFilters) -> IncidentPage:
    """Liste paginée des incidents (les plus récents d'abord, dédupliqués par vidéo)."""
    query = _base_query(filters)
    excluded = 0
    if filters.has_period:
        excluded = _count(session, query.where(Incident.occurred_at.is_(None)))
        if filters.start is not None:
            query = query.where(Incident.occurred_at >= filters.start)
        if filters.end is not None:
            query = query.where(Incident.occurred_at < filters.end)
    total = _count(session, query)
    items = list(
        session.scalars(
            query.order_by(
                Incident.occurred_at.desc().nulls_last(),
                Incident.created_at.desc(),
                Incident.id.desc(),
            )
            .limit(filters.limit)
            .offset(filters.offset)
        ).all()
    )
    return IncidentPage(items=items, total=total, excluded_without_time=excluded)


def get_incident(session: Session, incident_id: int) -> Incident | None:
    return session.get(Incident, incident_id)
