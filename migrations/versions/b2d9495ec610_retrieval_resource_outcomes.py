"""Keep independent resource outcomes on one private history row."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "b2d9495ec610"
down_revision = "499fe46250f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing article requests retain their original outcome and ordered matches.
    op.add_column(
        "retrieval_history", sa.Column("resource_outcomes", JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("retrieval_history", "resource_outcomes")
