"""Tables jobs et crossing_events.

Revision ID: 0001
Revises:
Create Date: 2026-12-22

Générée par `alembic revision --autogenerate`, puis relue : index décroissant sur finished_at
(décision B3 du 30/11), noms de contraintes issus de la convention de `storage/models.py`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("camera_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("video_sha256", sa.String(length=64), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("frames_processed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("frames_total", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'done', 'failed')", name=op.f("ck_jobs_status")
        ),
        sa.CheckConstraint("video_sha256 ~ '^[0-9a-f]{64}$'", name=op.f("ck_jobs_video_sha256")),
        sa.CheckConstraint("frames_processed >= 0", name=op.f("ck_jobs_frames_processed")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
    )
    op.create_index(
        "ix_jobs_camera_sha_finished",
        "jobs",
        ["camera_id", "video_sha256", sa.text("finished_at DESC")],
        unique=False,
    )
    op.create_table(
        "crossing_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("line_id", sa.String(length=64), nullable=False),
        sa.Column("direction", sa.String(length=3), nullable=False),
        sa.Column("tracker_id", sa.Integer(), nullable=False),
        sa.Column("class_name", sa.String(length=32), nullable=False),
        sa.Column("video_time_s", sa.Float(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("direction IN ('in', 'out')", name=op.f("ck_crossing_events_direction")),
        sa.CheckConstraint("video_time_s >= 0", name=op.f("ck_crossing_events_video_time_s")),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            name=op.f("fk_crossing_events_job_id_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crossing_events")),
    )
    op.create_index(op.f("ix_crossing_events_job_id"), "crossing_events", ["job_id"], unique=False)
    op.create_index(
        op.f("ix_crossing_events_occurred_at"), "crossing_events", ["occurred_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_crossing_events_occurred_at"), table_name="crossing_events")
    op.drop_index(op.f("ix_crossing_events_job_id"), table_name="crossing_events")
    op.drop_table("crossing_events")
    op.drop_index("ix_jobs_camera_sha_finished", table_name="jobs")
    op.drop_table("jobs")
