"""store chunk input token counts

Revision ID: 5185606d4d6d
Revises: ccb67868dc86
Create Date: 2026-12-19 19:34:59.645040

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "5185606d4d6d"
down_revision: Union[str, Sequence[str], None] = "ccb67868dc86"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "document_chunks", sa.Column("token_count", sa.Integer(), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("LOCK TABLE document_chunks IN ACCESS EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM document_chunks WHERE token_count IS NOT NULL) THEN
                RAISE EXCEPTION 'Downgrade would lose measured chunk token counts';
            END IF;
        END $$;
    """
    )
    op.drop_column("document_chunks", "token_count")
