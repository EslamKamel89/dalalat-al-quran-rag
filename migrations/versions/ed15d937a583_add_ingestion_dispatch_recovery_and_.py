"""add ingestion dispatch recovery and cancellation metadata

Revision ID: ed15d937a583
Revises: 5185606d4d6d
Create Date: 2026-12-21 01:53:30.679577

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "ed15d937a583"
down_revision: Union[str, Sequence[str], None] = "5185606d4d6d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add durable publication, recovery and cancellation history."""

    # Existing jobs retain their original status.
    # The new value becomes available after the migration commits.
    op.execute("ALTER TYPE ingestion_job_status ADD VALUE 'cancelled'")

    # Historical jobs have no recorded publication attempts.
    # Do not infer them from worker execution attempts.
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "dispatch_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "last_dispatch_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "last_dispatch_outcome",
            sa.Text(),
            nullable=True,
        ),
    )

    # Job 42 can accumulate manual recoveries independently
    # of its original publication and worker execution attempts.
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "recovery_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )

    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "last_recovery_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # A cancellation request and effective cancellation may occur
    # at different times while a worker finishes an atomic operation.
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "cancellation_requested_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "cancelled_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Restore the previous schema without discarding recorded history."""

    # Prevent concurrent writes between the history check
    # and removal of the new columns.
    op.execute("LOCK TABLE ingestion_jobs IN ACCESS EXCLUSIVE MODE")

    # Job 42 with even one recorded dispatch or recovery cannot
    # be represented completely by the previous schema.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM ingestion_jobs
                WHERE status::text = 'cancelled'
                   OR dispatch_attempts <> 0
                   OR last_dispatch_at IS NOT NULL
                   OR last_dispatch_outcome IS NOT NULL
                   OR recovery_attempts <> 0
                   OR last_recovery_at IS NOT NULL
                   OR cancellation_requested_at IS NOT NULL
                   OR cancelled_at IS NOT NULL
            )
            THEN
                RAISE EXCEPTION
                    'Downgrade would lose ingestion dispatch, recovery or cancellation history';
            END IF;
        END $$;
        """
    )

    op.drop_column("ingestion_jobs", "cancelled_at")
    op.drop_column("ingestion_jobs", "cancellation_requested_at")
    op.drop_column("ingestion_jobs", "last_recovery_at")
    op.drop_column("ingestion_jobs", "recovery_attempts")
    op.drop_column("ingestion_jobs", "last_dispatch_outcome")
    op.drop_column("ingestion_jobs", "last_dispatch_at")
    op.drop_column("ingestion_jobs", "dispatch_attempts")

    # Restore the original four-value PostgreSQL enum.
    # Existing QUEUED, RUNNING, COMPLETED and FAILED rows retain
    # their exact status through the text conversion.
    op.execute(
        """
        ALTER TYPE ingestion_job_status
        RENAME TO ingestion_job_status_with_cancelled
        """
    )

    op.execute(
        """
        CREATE TYPE ingestion_job_status AS ENUM (
            'queued',
            'running',
            'completed',
            'failed'
        )
        """
    )

    op.execute(
        """
        ALTER TABLE ingestion_jobs
        ALTER COLUMN status
        TYPE ingestion_job_status
        USING status::text::ingestion_job_status
        """
    )

    op.execute("DROP TYPE ingestion_job_status_with_cancelled")
