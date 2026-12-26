"""add retrieval history

Revision ID: 499fe46250f3
Revises: ed15d937a583
Create Date: 2026-12-24 14:58:31.407731

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "499fe46250f3"
down_revision: Union[str, Sequence[str], None] = "ed15d937a583"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "retrieval_history",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("matches", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "channel IN ('public', 'api', 'mcp')", name="ck_retrieval_channel"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(matches) = 'array' AND (outcome = 'success') = (jsonb_array_length(matches) > 0)",
            name="ck_retrieval_matches",
        ),
        sa.CheckConstraint(
            "outcome IN ('success', 'empty', 'failed')", name="ck_retrieval_outcome"
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("retrieval_history")
