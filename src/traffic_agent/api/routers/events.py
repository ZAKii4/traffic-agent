"""Lecture des passages comptés, filtrés et paginés."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status

from traffic_agent.api.deps import SessionFactoryDep, UserDep
from traffic_agent.api.errors import problem_responses
from traffic_agent.api.schemas import EventOut, EventPageOut
from traffic_agent.services.events import EventFilters, format_events_csv, list_events

router = APIRouter(prefix="/api/v1/events", tags=["passages"])


def _validate_period(start: datetime | None, end: datetime | None) -> None:
    for name, value in (("start", start), ("end", end)):
        if value is not None and value.tzinfo is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{name} doit préciser le fuseau (ex. +01:00 ou Z)",
            )
    if start is not None and end is not None and start >= end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start doit précéder end")


@router.get(
    "",
    response_model=EventPageOut,
    summary="Lister les passages comptés",
    description=(
        "Sans `job_id`, seuls les passages du dernier traitement terminé de chaque vidéo sont "
        "renvoyés (une vidéo envoyée deux fois n'est pas comptée deux fois) ; `all_runs=true` "
        "renvoie tous les traitements. `start` et `end` portent sur l'heure réelle du passage."
    ),
    responses=problem_responses(401, 422),
)
def get_events(
    user: UserDep,
    sessions: SessionFactoryDep,
    camera_id: str | None = None,
    line_id: str | None = None,
    direction: Literal["in", "out"] | None = None,
    class_name: str | None = None,
    start: Annotated[datetime | None, Query(description="Début inclus, avec fuseau")] = None,
    end: Annotated[datetime | None, Query(description="Fin exclue, avec fuseau")] = None,
    job_id: uuid.UUID | None = None,
    all_runs: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EventPageOut:
    _validate_period(start, end)
    filters = EventFilters(
        camera_id=camera_id,
        line_id=line_id,
        direction=direction,
        class_name=class_name,
        start=start,
        end=end,
        job_id=job_id,
        all_runs=all_runs,
        limit=limit,
        offset=offset,
    )
    with sessions() as session:
        page = list_events(session, filters)
        items = [
            EventOut(
                id=row.event.id,
                job_id=row.event.job_id,
                camera_id=row.camera_id,
                line_id=row.event.line_id,
                direction=row.event.direction,
                tracker_id=row.event.tracker_id,
                class_name=row.event.class_name,
                video_time_s=row.event.video_time_s,
                occurred_at=row.event.occurred_at,
            )
            for row in page.items
        ]
    return EventPageOut(
        items=items,
        total=page.total,
        limit=limit,
        offset=offset,
        excluded_without_time=page.excluded_without_time,
    )


@router.get(
    "/export",
    summary="Exporter les passages filtrés au format CSV",
    description=(
        "Applique les mêmes filtres et la même déduplication que `GET /api/v1/events`, "
        "puis renvoie un fichier CSV UTF-8 téléchargeable."
    ),
    responses={
        200: {
            "description": "Fichier CSV des passages",
            "content": {"text/csv": {}},
        },
        **problem_responses(401, 422),
    },
)
def export_events(
    user: UserDep,
    sessions: SessionFactoryDep,
    camera_id: str | None = None,
    line_id: str | None = None,
    direction: Literal["in", "out"] | None = None,
    class_name: str | None = None,
    start: Annotated[datetime | None, Query(description="Début inclus, avec fuseau")] = None,
    end: Annotated[datetime | None, Query(description="Fin exclue, avec fuseau")] = None,
    job_id: uuid.UUID | None = None,
    all_runs: bool = False,
    limit: Annotated[int, Query(ge=1, le=50000)] = 10000,
) -> Response:
    _validate_period(start, end)
    filters = EventFilters(
        camera_id=camera_id,
        line_id=line_id,
        direction=direction,
        class_name=class_name,
        start=start,
        end=end,
        job_id=job_id,
        all_runs=all_runs,
        limit=limit,
        offset=0,
    )
    with sessions() as session:
        page = list_events(session, filters)
        content = format_events_csv(page.items)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="events.csv"'},
    )
