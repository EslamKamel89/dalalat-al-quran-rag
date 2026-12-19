"""retain incompatible generation identity

Revision ID: ccb67868dc86
Revises: c38ba48d8ef3
Create Date: 2026-12-19 19:25:33.035012

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "ccb67868dc86"
down_revision: Union[str, Sequence[str], None] = "c38ba48d8ef3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "ingestion_job_items",
        sa.Column("incompatible_generation_id", sa.BigInteger(), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("LOCK TABLE ingestion_job_items IN ACCESS EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM ingestion_job_items WHERE incompatible_generation_id IS NOT NULL)
            THEN
                RAISE EXCEPTION 'Downgrade would lose incompatible generation history';
            END IF;
        END $$;
    """
    )
    op.drop_column("ingestion_job_items", "incompatible_generation_id")
