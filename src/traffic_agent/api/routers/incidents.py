"""Consultation des incidents détectés par le moteur de règles (étape I-1)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, HTTPException, Query, status

from traffic_agent.api.deps import SessionFactoryDep, UserDep
from traffic_agent.api.errors import problem_responses
from traffic_agent.api.schemas import IncidentOut, IncidentPageOut
from traffic_agent.rules import RuleType, Severity
from traffic_agent.services.incidents import IncidentFilters, get_incident, list_incidents
from traffic_agent.storage.models import Incident

VlmStatus = Literal["not_requested", "pending", "done", "failed"]

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])


def _incident_out(incident: Incident) -> IncidentOut:
    return IncidentOut(
        id=incident.id,
        job_id=incident.job_id,
        camera_id=incident.camera_id,
        rule_type=cast(RuleType, incident.rule_type),
        severity=cast(Severity, incident.severity),
        video_time_s=incident.video_time_s,
        occurred_at=incident.occurred_at,
        summary=incident.summary,
        details=dict(incident.details),
        frame_path=incident.frame_path,
        vlm_status=cast(VlmStatus, incident.vlm_status),
        vlm_summary=incident.vlm_summary,
        created_at=incident.created_at,
    )


@router.get(
    "",
    response_model=IncidentPageOut,
    summary="Lister les incidents détectés (les plus récents en premier)",
    responses=problem_responses(401, 422),
)
def list_incidents_route(
    user: UserDep,
    sessions: SessionFactoryDep,
    camera_id: str | None = None,
    rule_type: RuleType | None = None,
    severity: Severity | None = None,
    vlm_status: VlmStatus | None = None,
    start: Annotated[datetime | None, Query(description="Début inclus, avec fuseau")] = None,
    end: Annotated[datetime | None, Query(description="Fin exclue, avec fuseau")] = None,
    job_id: uuid.UUID | None = None,
    all_runs: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentPageOut:
    for name, value in (("start", start), ("end", end)):
        if value is not None and value.tzinfo is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{name} doit préciser le fuseau (ex. +01:00 ou Z)",
            )
    if start is not None and end is not None and start >= end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start doit précéder end")
    filters = IncidentFilters(
        camera_id=camera_id,
        rule_type=rule_type,
        severity=severity,
        vlm_status=vlm_status,
        start=start,
        end=end,
        job_id=job_id,
        all_runs=all_runs,
        limit=limit,
        offset=offset,
    )
    with sessions() as session:
        page = list_incidents(session, filters)
        items = [_incident_out(inc) for inc in page.items]
    return IncidentPageOut(
        items=items,
        total=page.total,
        limit=limit,
        offset=offset,
        excluded_without_time=page.excluded_without_time,
    )


@router.get(
    "/{incident_id}",
    response_model=IncidentOut,
    summary="Détails d'un incident (règle, contexte et diagnostic VLM)",
    responses=problem_responses(401, 404, 422),
)
def get_incident_route(user: UserDep, incident_id: int, sessions: SessionFactoryDep) -> IncidentOut:
    with sessions() as session:
        incident = get_incident(session, incident_id)
        if incident is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident introuvable")
        return _incident_out(incident)
