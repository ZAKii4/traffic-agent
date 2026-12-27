"""Schémas d'entrée et de sortie de l'API (ils apparaissent dans la documentation Swagger)."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class Detection(BaseModel):
    class_name: str
    confidence: float = Field(ge=0, le=1)
    box: tuple[float, float, float, float] = Field(description="x1, y1, x2, y2 en pixels")


class CountResponse(BaseModel):
    total: int
    by_class: dict[str, int]
    detections: list[Detection]

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "total": 2,
                    "by_class": {"car": 1, "truck": 1},
                    "detections": [
                        {"class_name": "car", "confidence": 0.91, "box": [10, 20, 110, 90]},
                        {"class_name": "truck", "confidence": 0.84, "box": [200, 40, 380, 210]},
                    ],
                }
            ]
        }
    }


class Health(BaseModel):
    status: str
    model_loaded: bool


class ReadyOut(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "disabled", "unavailable"]] = Field(
        description="model, database, queue : « disabled » = modèle désactivé par configuration"
    )


class VideoAccepted(BaseModel):
    job_id: uuid.UUID
    status: str
    status_url: str = Field(description="Route à interroger pour suivre le traitement")


class JobProgress(BaseModel):
    frames_processed: int
    frames_total: int | None
    percent: float | None


class LineTotalOut(BaseModel):
    line_id: str
    direction: str = Field(description="« in » ou « out » (convention de la ligne)")
    class_name: str
    count: int


class JobOut(BaseModel):
    id: uuid.UUID
    camera_id: str
    status: str = Field(description="pending, running, done ou failed")
    video_sha256: str
    recorded_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    progress: JobProgress
    error: str | None
    total: int
    totals: list[LineTotalOut]


class JobPageOut(BaseModel):
    items: list[JobOut]
    total: int = Field(description="Nombre de jobs correspondant aux filtres")
    limit: int
    offset: int


class EventOut(BaseModel):
    id: int
    job_id: uuid.UUID
    camera_id: str
    line_id: str
    direction: str
    tracker_id: int
    class_name: str
    video_time_s: float = Field(description="Secondes depuis le début de la vidéo")
    occurred_at: datetime | None = Field(
        description="Heure réelle (UTC) ; nulle si l'heure d'enregistrement est inconnue"
    )


class EventPageOut(BaseModel):
    items: list[EventOut]
    total: int = Field(description="Nombre de passages correspondant aux filtres")
    limit: int
    offset: int
    excluded_without_time: int = Field(
        description="Passages exclus par le filtre de période faute d'heure réelle connue"
    )


class LineOut(BaseModel):
    id: str
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)
    x2: float = Field(ge=0, le=1)
    y2: float = Field(ge=0, le=1)


class CameraOut(BaseModel):
    id: str
    description: str
    stride: int
    classes: list[int]
    lines: list[LineOut]


class CameraListOut(BaseModel):
    items: list[CameraOut]
    total: int


class TimeBucketOut(BaseModel):
    bucket_start: datetime = Field(description="Début de la tranche temporelle (UTC)")
    count: int


class TrafficStatsOut(BaseModel):
    total: int = Field(description="Nombre total de passages correspondant aux filtres")
    excluded_without_time: int = Field(
        description="Passages exclus par le filtre de période faute d'heure réelle connue"
    )
    by_class: dict[str, int]
    by_direction: dict[str, int]
    by_line: dict[str, int]
    by_camera: dict[str, int]
    series: list[TimeBucketOut] = Field(
        description="Série temporelle UTC si `bucket` est précisé (passages avec heure connue)"
    )


class IncidentOut(BaseModel):
    id: int
    job_id: uuid.UUID
    camera_id: str
    rule_type: Literal["wrong_way", "congestion", "heavy_vehicle_surge", "camera_silence"]
    severity: Literal["low", "medium", "high"]
    video_time_s: float
    occurred_at: datetime | None
    summary: str
    details: dict[str, Any]
    frame_path: str | None
    vlm_status: Literal["not_requested", "pending", "done", "failed"]
    vlm_summary: str | None
    created_at: datetime


class IncidentPageOut(BaseModel):
    items: list[IncidentOut]
    total: int = Field(description="Nombre d'incidents correspondant aux filtres")
    limit: int
    offset: int
    excluded_without_time: int = Field(
        description="Incidents exclus par le filtre de période faute d'heure réelle connue"
    )


class AgentAskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000, description="Question en langage naturel")
    camera_id: str | None = Field(default=None, description="Filtrer sur une caméra précise")
    start: datetime | None = Field(default=None, description="Début inclus, avec fuseau")
    end: datetime | None = Field(default=None, description="Fin exclue, avec fuseau")
    top_k_law: int = Field(default=3, ge=1, le=10, description="Nombre d'articles juridiques RAG")


class LawSourceOut(BaseModel):
    code_ref: str
    article: str
    title: str
    category: str
    content: str
    similarity: float


class AgentAskOut(BaseModel):
    answer: str
    intent: Literal["stats", "incidents", "law", "mixed"]
    provider: str = Field(description="« local » sans LLM externe, ou nom du modèle configuré")
    sql_used: str | None
    data: dict[str, Any]
    law_sources: list[LawSourceOut]
