"""create article and embedding tables

Revision ID: eea54a68db7d
Revises: dc7401cb63e0
Create Date: 2026-12-13 23:49:39.343335

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "eea54a68db7d"
down_revision: Union[str, Sequence[str], None] = "dc7401cb63e0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

source_type = postgresql.ENUM(
    "article", "tag", "verse_explanation", name="source_type", create_type=False
)
generation_status = postgresql.ENUM(
    "building",
    "complete",
    "failed",
    "retired",
    name="document_generation_status",
    create_type=False,
)
article_indexing_status = postgresql.ENUM(
    "pending",
    "cleaned",
    "chunked",
    "indexed",
    "skipped",
    name="article_indexing_status",
    create_type=False,
)


def upgrade() -> None:
    """Upgrade schema."""
    source_type.create(op.get_bind(), checkfirst=False)
    generation_status.create(op.get_bind(), checkfirst=False)
    article_indexing_status.create(op.get_bind(), checkfirst=False)

    op.create_table(
        "document_generations",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("source_type", source_type, nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("source_version_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", generation_status, nullable=False),
        sa.Column("expected_chunk_count", sa.Integer(), nullable=False),
        sa.Column("persisted_chunk_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_document_generations_source",
        "document_generations",
        ["source_type", "source_id"],
        unique=False,
    )
    op.create_table(
        "embedding_models",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model_name", sa.Text(), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column(
            "configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "model_name",
            "dimensions",
            "version",
            "configuration",
            name="uq_embedding_models_configuration",
        ),
    )
    op.create_table(
        "articles",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("upstream_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cleaned_html", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_ingestion_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=True),
        sa.Column("series", sa.Integer(), nullable=True),
        sa.Column("parent", sa.Integer(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=True),
        sa.Column("indexing_status", article_indexing_status, nullable=False),
        sa.Column("active_generation_id", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["active_generation_id"],
            ["document_generations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("upstream_id", name="uq_articles_upstream_id"),
    )
    op.create_table(
        "document_chunks",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("generation_id", sa.BigInteger(), nullable=False),
        sa.Column("source_type", source_type, nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("source_version_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("section", sa.Text(), nullable=True),
        sa.Column("start_offset", sa.Integer(), nullable=True),
        sa.Column("end_offset", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["generation_id"],
            ["document_generations.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_type",
            "source_id",
            "generation_id",
            "chunk_index",
            name="uq_document_chunks_source_generation_index",
        ),
    )
    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.BigInteger(), nullable=False),
        sa.Column("embedding_model_id", sa.BigInteger(), nullable=False),
        sa.Column("embedding", VECTOR(), nullable=False),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
        ),
        sa.ForeignKeyConstraint(
            ["embedding_model_id"],
            ["embedding_models.id"],
        ),
        sa.PrimaryKeyConstraint("chunk_id", "embedding_model_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("chunk_embeddings")
    op.drop_table("document_chunks")
    op.drop_table("articles")
    op.drop_table("embedding_models")
    op.drop_index("ix_document_generations_source", table_name="document_generations")
    op.drop_table("document_generations")
    article_indexing_status.drop(op.get_bind(), checkfirst=False)
    generation_status.drop(op.get_bind(), checkfirst=False)
    source_type.drop(op.get_bind(), checkfirst=False)
