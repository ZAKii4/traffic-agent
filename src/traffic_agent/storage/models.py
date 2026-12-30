"""Tables de la base : jobs de traitement vidéo et passages comptés.

Les contraintes (statuts, sens, format de l'empreinte) sont vérifiées par PostgreSQL lui-même :
une donnée invalide est refusée même si elle n'arrive pas par l'API.
"""

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JOB_STATUSES = ("pending", "running", "done", "failed")
DIRECTIONS = ("in", "out")
INCIDENT_RULE_TYPES = ("wrong_way", "congestion", "heavy_vehicle_surge", "camera_silence")
INCIDENT_SEVERITIES = ("low", "medium", "high")
VLM_STATUSES = ("not_requested", "pending", "done", "failed")
LAW_EMBEDDING_DIM = 384

# Noms de contraintes explicites : des migrations Alembic stables et lisibles.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Job(Base):
    """Traitement d'une vidéo envoyée à l'API."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(_in_list("status", JOB_STATUSES), name="status"),
        CheckConstraint("video_sha256 ~ '^[0-9a-f]{64}$'", name="video_sha256"),
        CheckConstraint("frames_processed >= 0", name="frames_processed"),
        # Recherche du dernier job terminé pour une caméra et une vidéo (GET /events, étape B5).
        Index(
            "ix_jobs_camera_sha_finished",
            "camera_id",
            "video_sha256",
            text("finished_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    video_sha256: Mapped[str] = mapped_column(String(64))
    # Heure de début de l'enregistrement, avec fuseau ; inconnue si l'utilisateur ne la donne pas.
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    frames_processed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    frames_total: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    events: Mapped[list["CrossingEvent"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )
    incidents: Mapped[list["Incident"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )


class CrossingEvent(Base):
    """Franchissement d'une ligne de comptage par un véhicule suivi."""

    __tablename__ = "crossing_events"
    __table_args__ = (
        CheckConstraint(_in_list("direction", DIRECTIONS), name="direction"),
        CheckConstraint("video_time_s >= 0", name="video_time_s"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    line_id: Mapped[str] = mapped_column(String(64))
    direction: Mapped[str] = mapped_column(String(3))
    tracker_id: Mapped[int] = mapped_column(Integer)
    class_name: Mapped[str] = mapped_column(String(32))
    # Temps dans la vidéo, pas l'heure système : un retraitement donne les mêmes valeurs.
    video_time_s: Mapped[float] = mapped_column(Float)
    # recorded_at + video_time_s, en UTC ; nul si l'heure d'enregistrement est inconnue.
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    job: Mapped[Job] = relationship(back_populates="events")


class Incident(Base):
    """Anomalie détectée par le moteur de règles (et enrichissable par le VLM, étape I)."""

    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(_in_list("rule_type", INCIDENT_RULE_TYPES), name="rule_type"),
        CheckConstraint(_in_list("severity", INCIDENT_SEVERITIES), name="severity"),
        CheckConstraint(_in_list("vlm_status", VLM_STATUSES), name="vlm_status"),
        CheckConstraint("video_time_s >= 0", name="video_time_s"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    camera_id: Mapped[str] = mapped_column(String(64), index=True)
    rule_type: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    video_time_s: Mapped[float] = mapped_column(Float)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    summary: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # Champs réservés à la validation VLM asynchrone sur frame floutée (étape I-2).
    frame_path: Mapped[str | None] = mapped_column(Text)
    vlm_status: Mapped[str] = mapped_column(
        String(16), default="not_requested", server_default="not_requested"
    )
    vlm_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job: Mapped[Job] = relationship(back_populates="incidents")


class LawChunk(Base):
    """Extraits vectorisés du Code de la Route marocain (Loi 52-05) et Loi 09-08 (pgvector)."""

    __tablename__ = "law_chunks"
    __table_args__ = (UniqueConstraint("code_ref", "article"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code_ref: Mapped[str] = mapped_column(String(32), index=True)
    article: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(256))
    category: Mapped[str] = mapped_column(String(64), index=True)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(LAW_EMBEDDING_DIM))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
