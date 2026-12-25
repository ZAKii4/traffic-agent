"""Statistiques agrégées sur les passages comptés (pour dashboard et agent IA)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status

from traffic_agent.api.deps import SessionFactoryDep, UserDep
from traffic_agent.api.errors import problem_responses
from traffic_agent.api.schemas import TimeBucketOut, TrafficStatsOut
from traffic_agent.services.events import StatsFilters, TimeBucketKind, get_traffic_stats

router = APIRouter(prefix="/api/v1/stats", tags=["statistiques"])


@router.get(
    "",
    response_model=TrafficStatsOut,
    summary="Agrégations de trafic par classe, sens, ligne, caméra et tranche temporelle",
    description=(
        "Par défaut, seuls les passages du dernier traitement terminé de chaque vidéo sont "
        "agrégés (`all_runs=true` pour inclure tous les traitements). `bucket=hour` ou `day` "
        "ajoute une série temporelle UTC sur les passages dont l'heure réelle est connue."
    ),
    responses=problem_responses(401, 422),
)
def get_stats(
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
    bucket: Annotated[
        TimeBucketKind | None,
        Query(description="Découpage temporel UTC : `hour` ou `day`"),
    ] = None,
) -> TrafficStatsOut:
    for name, value in (("start", start), ("end", end)):
        if value is not None and value.tzinfo is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{name} doit préciser le fuseau (ex. +01:00 ou Z)",
            )
    if start is not None and end is not None and start >= end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start doit précéder end")
    filters = StatsFilters(
        camera_id=camera_id,
        line_id=line_id,
        direction=direction,
        class_name=class_name,
        start=start,
        end=end,
        job_id=job_id,
        all_runs=all_runs,
        bucket=bucket,
    )
    with sessions() as session:
        stats = get_traffic_stats(session, filters)
    return TrafficStatsOut(
        total=stats.total,
        excluded_without_time=stats.excluded_without_time,
        by_class=stats.by_class,
        by_direction=stats.by_direction,
        by_line=stats.by_line,
        by_camera=stats.by_camera,
        series=[
            TimeBucketOut(bucket_start=item.bucket_start, count=item.count) for item in stats.series
        ],
    )
