"""Extension pgvector et table law_chunks pour le RAG juridique (étape H).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "law_chunks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("code_ref", sa.String(length=32), nullable=False),
        sa.Column("article", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_law_chunks")),
        sa.UniqueConstraint("code_ref", "article", name=op.f("uq_law_chunks_code_ref_article")),
    )
    op.create_index(op.f("ix_law_chunks_category"), "law_chunks", ["category"], unique=False)
    op.create_index(op.f("ix_law_chunks_code_ref"), "law_chunks", ["code_ref"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_law_chunks_code_ref"), table_name="law_chunks")
    op.drop_index(op.f("ix_law_chunks_category"), table_name="law_chunks")
    op.drop_table("law_chunks")
