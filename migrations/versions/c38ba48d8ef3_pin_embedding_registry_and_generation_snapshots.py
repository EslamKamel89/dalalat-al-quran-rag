"""pin embedding registry and generation snapshots

Revision ID: c38ba48d8ef3
Revises: 071b7cb014c1
Create Date: 2026-12-19 19:20:53.622001

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c38ba48d8ef3"
down_revision: Union[str, Sequence[str], None] = "071b7cb014c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Keep the original plain-text row and its vectors under their original ID.
# A job selecting openai-large-v1 will use this separate, prefixed configuration.
SEED = """
    'openai', 'text-embedding-3-large', 3072, '1',
    '{"encoding": "cl100k_base", "max_input_tokens": 8192, "input_format_version": "v1"}'::jsonb,
    'openai-large-v1'
"""
COLUMNS = "provider, model_name, dimensions, version, configuration, configuration_key"


def upgrade() -> None:
    op.add_column(
        "embedding_models", sa.Column("configuration_key", sa.Text(), nullable=True)
    )
    op.create_unique_constraint(
        "uq_embedding_models_configuration_key",
        "embedding_models",
        ["configuration_key"],
    )
    # An exact pre-existing configuration must not be silently claimed by this
    # revision. The composite constraint aborts the transaction on a collision.
    op.execute(f"INSERT INTO embedding_models ({COLUMNS}) VALUES ({SEED})")

    for table in ("ingestion_jobs", "document_generations"):
        op.add_column(
            table, sa.Column("embedding_model_id", sa.BigInteger(), nullable=True)
        )
        op.create_foreign_key(
            f"fk_{table}_embedding_model",
            table,
            "embedding_models",
            ["embedding_model_id"],
            ["id"],
        )
    op.add_column(
        "document_generations",
        sa.Column("source_ingested_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    # Hold the tables through the checks and DDL so a concurrent job cannot
    # pin a model or store a vector between validation and removal.
    op.execute(
        "LOCK TABLE ingestion_jobs, document_generations, embedding_models, "
        "chunk_embeddings IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM ingestion_jobs WHERE embedding_model_id IS NOT NULL)
               OR EXISTS (SELECT FROM document_generations
                          WHERE embedding_model_id IS NOT NULL OR source_ingested_at IS NOT NULL)
               OR EXISTS (SELECT FROM embedding_models WHERE configuration_key IS NOT NULL
                          AND configuration_key <> 'openai-large-v1')
               OR EXISTS (SELECT FROM chunk_embeddings e JOIN embedding_models m
                          ON m.id = e.embedding_model_id WHERE m.configuration_key = 'openai-large-v1')
            THEN
                RAISE EXCEPTION 'Downgrade would lose embedding registry history';
            END IF;
            DELETE FROM embedding_models WHERE ({COLUMNS}) = ({SEED});
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Expected unchanged openai-large-v1 seed';
            END IF;
        END $$;
    """
    )
    op.drop_column("document_generations", "source_ingested_at")
    for table in ("document_generations", "ingestion_jobs"):
        op.drop_constraint(f"fk_{table}_embedding_model", table, type_="foreignkey")
        op.drop_column(table, "embedding_model_id")
    op.drop_constraint(
        "uq_embedding_models_configuration_key", "embedding_models", type_="unique"
    )
    op.drop_column("embedding_models", "configuration_key")
