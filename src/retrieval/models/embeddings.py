from typing import Any

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import BigInteger, Column, Identity, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class EmbeddingModel(SQLModel, table=True):
    __tablename__ = "embedding_models"  # type: ignore
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "model_name",
            "dimensions",
            "version",
            "configuration",
            name="uq_embedding_models_configuration",
        ),
    )
    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    provider: str = Field(sa_type=Text, nullable=False)
    model_name: str = Field(sa_type=Text, nullable=False)
    dimensions: int
    version: str = Field(sa_type=Text, nullable=False)
    configuration: dict[str, Any] = Field(sa_type=JSONB, nullable=False)


class ChunkEmbedding(SQLModel, table=True):
    __tablename__ = "chunk_embeddings"  # type: ignore
    chunk_id: int = Field(
        sa_type=BigInteger, primary_key=True, foreign_key="document_chunks.id"
    )
    embedding_model_id: int = Field(
        sa_type=BigInteger, primary_key=True, foreign_key="embedding_models.id"
    )
    embedding: list[float] = Field(sa_type=VECTOR, nullable=False)
