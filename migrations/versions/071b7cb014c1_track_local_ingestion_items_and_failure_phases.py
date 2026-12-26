"""track local ingestion items and failure phases

Revision ID: 071b7cb014c1
Revises: 826905648d0f
Create Date: 2026-12-19 15:19:07.443130

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "071b7cb014c1"
down_revision: Union[str, Sequence[str], None] = "826905648d0f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE = "ingestion_job_items"
OUTCOME = "ck_ingestion_job_items_outcome"
MIRROR_OUTCOME = """
    (is_missing AND source_id IS NOT NULL AND snapshot_ingested_at IS NOT NULL
     AND action IS NULL AND NOT failed)
    OR (NOT is_missing AND ((action IS NOT NULL AND source_id IS NOT NULL)
                            OR (action IS NULL AND failed)))
"""


def upgrade() -> None:
    # Job 42's existing observations get local_only=false. Historical failures
    # keep failed_phase=NULL because their exact phase was never recorded.
    op.add_column(
        TABLE,
        sa.Column(
            "local_only", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    # ingestion_jobs.phase already owns this PostgreSQL type.
    phase = postgresql.ENUM(
        "synchronize",
        "prepare",
        "chunk",
        "embed",
        name="ingestion_phase",
        create_type=False,
    )
    op.add_column(TABLE, sa.Column("failed_phase", phase, nullable=True))

    # Job 43 embeds source_id=17 locally. With local_only=true, action=NULL
    # is valid even on success, and is_missing must stay false.
    op.drop_constraint(OUTCOME, TABLE, type_="check")
    op.create_check_constraint(
        OUTCOME,
        TABLE,
        f"""
        (local_only AND NOT is_missing AND source_id IS NOT NULL AND action IS NULL)
        OR (NOT local_only AND ({MIRROR_OUTCOME}))
        """,
    )


def downgrade() -> None:
    # The old schema cannot distinguish job 43's local failure from an IOQS
    # failure. Lock before checking so a concurrent write cannot lose history.
    op.execute("LOCK TABLE ingestion_job_items IN ACCESS EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM ingestion_job_items
                WHERE local_only OR failed_phase IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Downgrade would lose local-only or failure-phase history';
            END IF;
        END $$;
    """
    )
    op.drop_constraint(OUTCOME, TABLE, type_="check")
    op.create_check_constraint(OUTCOME, TABLE, MIRROR_OUTCOME)
    op.drop_column(TABLE, "failed_phase")
    op.drop_column(TABLE, "local_only")
