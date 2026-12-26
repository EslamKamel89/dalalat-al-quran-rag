"""create ingestion jobs and items

Revision ID: 826905648d0f
Revises: eea54a68db7d
Create Date: 2026-12-15 19:35:58.454767

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "826905648d0f"
down_revision: Union[str, Sequence[str], None] = "eea54a68db7d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# source_type belongs to the article schema revision.
source_type = postgresql.ENUM(
    "article", "tag", "verse_explanation", name="source_type", create_type=False
)
ingestion_mode = postgresql.ENUM(
    "sync_only",
    "prepare_only",
    "chunk_only",
    "embed_only",
    "full",
    name="ingestion_mode",
    create_type=False,
)
ingestion_phase = postgresql.ENUM(
    "synchronize",
    "prepare",
    "chunk",
    "embed",
    name="ingestion_phase",
    create_type=False,
)
ingestion_job_status = postgresql.ENUM(
    "queued",
    "running",
    "completed",
    "failed",
    name="ingestion_job_status",
    create_type=False,
)
mirror_action = postgresql.ENUM(
    "insert",
    "update",
    "unchanged",
    "soft_delete",
    "stale",
    "restore",
    name="mirror_action",
    create_type=False,
)


def upgrade() -> None:
    """Upgrade schema."""
    ingestion_mode.create(op.get_bind())
    ingestion_phase.create(op.get_bind())
    ingestion_job_status.create(op.get_bind())
    mirror_action.create(op.get_bind())
    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("source_type", source_type, nullable=False),
        # Job 42 with mode="embed_only" starts at phase="embed".
        # The caller supplies phase even when mode defaults to "full".
        sa.Column(
            "mode", ingestion_mode, server_default=sa.text("'full'"), nullable=False
        ),
        sa.Column("phase", ingestion_phase, nullable=False),
        sa.Column("status", ingestion_job_status, nullable=False),
        sa.Column(
            "next_page", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("page_size", sa.Integer(), nullable=False),
        sa.Column("expected_total", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "inventory_complete",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "attempts", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "ingestion_job_items",
        sa.Column("job_id", sa.BigInteger(), nullable=False),
        sa.Column("source_type", source_type, nullable=False),
        sa.Column("upstream_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("action", mirror_action, nullable=True),
        sa.Column("snapshot_ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("snapshot_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "is_missing", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "failed", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.CheckConstraint(
            "\n            (is_missing AND source_id IS NOT NULL AND snapshot_ingested_at IS NOT NULL\n             AND action IS NULL AND NOT failed)\n            OR (NOT is_missing AND ((action IS NOT NULL AND source_id IS NOT NULL)\n                                    OR (action IS NULL AND failed)))\n            ",
            name="ck_ingestion_job_items_outcome",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.id"],
        ),
        sa.PrimaryKeyConstraint("job_id", "source_type", "upstream_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("ingestion_job_items")
    op.drop_table("ingestion_jobs")
    mirror_action.drop(op.get_bind())
    ingestion_job_status.drop(op.get_bind())
    ingestion_phase.drop(op.get_bind())
    ingestion_mode.drop(op.get_bind())
