from datetime import datetime
from enum import StrEnum
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Identity,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlmodel import Field, Relationship, SQLModel


class SourceType(StrEnum):
    ARTICLE = "article"
    TAG = "tag"
    VERSE_EXPLANATION = "verse_explanation"


class ArticleIndexingStatus(StrEnum):
    """Track article processing progress across ingestion phases."""

    PENDING = "pending"

    # Article 17 has persisted sanitized HTML.
    # indexing_status = CLEANED makes it eligible for chunking.
    CLEANED = "cleaned"

    # Article 17 now has 12 persisted chunks in a BUILDING generation.
    # indexing_status = CHUNKED makes it eligible for embedding.
    CHUNKED = "chunked"

    INDEXED = "indexed"
    SKIPPED = "skipped"


class DocumentGenerationStatus(StrEnum):
    BUILDING = "building"
    COMPLETE = "complete"
    FAILED = "failed"
    RETIRED = "retired"


SOURCE_TYPE = ENUM(
    SourceType,
    name="source_type",
    values_callable=lambda members: [member.value for member in members],
)

ARTICLE_INDEXING_STATUS = ENUM(
    ArticleIndexingStatus,
    name="article_indexing_status",
    values_callable=lambda members: [member.value for member in members],
)

DOCUMENT_GENERATION_STATUS = ENUM(
    DocumentGenerationStatus,
    name="document_generation_status",
    values_callable=lambda members: [member.value for member in members],
)


class Article(SQLModel, table=True):
    __tablename__ = "articles"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (UniqueConstraint("upstream_id", name="uq_articles_upstream_id"),)
    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    upstream_id: int = Field(sa_type=BigInteger, nullable=False)
    name: str = Field(sa_type=Text, nullable=False)
    description: str | None = Field(default=None, sa_type=Text)
    cleaned_html: str | None = Field(default=None, sa_type=Text)
    created_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    updated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    deleted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    last_ingestion_time: datetime = Field(
        sa_type=DateTime(timezone=True), nullable=False
    )
    seq: int | None = None
    series: int | None = None
    parent: int | None = None
    enabled: bool | None = None
    indexing_status: ArticleIndexingStatus = Field(
        sa_type=ARTICLE_INDEXING_STATUS, nullable=False
    )
    active_generation_id: int | None = Field(
        default=None, sa_type=BigInteger, foreign_key="document_generations.id"
    )
    active_generation: Optional["DocumentGeneration"] = Relationship()


class DocumentGeneration(SQLModel, table=True):
    __tablename__ = "document_generations"  # type: ignore
    __table_args__ = (
        Index("ix_document_generations_source", "source_type", "source_id"),
    )
    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    source_type: SourceType = Field(sa_type=SOURCE_TYPE, nullable=False)
    source_id: int = Field(sa_type=BigInteger, nullable=False)
    source_version_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    # Generation 73 will copy job 42's embedding_model_id and article 17's
    # last_ingestion_time. Historical builds have no verified local snapshot.
    embedding_model_id: int | None = Field(
        default=None, sa_type=BigInteger, foreign_key="embedding_models.id"
    )
    source_ingested_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    status: DocumentGenerationStatus = Field(
        sa_type=DOCUMENT_GENERATION_STATUS, nullable=False
    )
    expected_chunk_count: int
    persisted_chunk_count: int
    created_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False)
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    chunks: list["DocumentChunk"] = Relationship(back_populates="generation")


class DocumentChunk(SQLModel, table=True):
    __tablename__ = "document_chunks"  # type: ignore
    __table_args__ = (
        UniqueConstraint(
            "source_type",
            "source_id",
            "generation_id",
            "chunk_index",
            name="uq_document_chunks_source_generation_index",
        ),
    )
    id: int | None = Field(default=None, primary_key=True, sa_type=BigInteger)
    generation_id: int = Field(
        sa_type=BigInteger, foreign_key="document_generations.id", nullable=False
    )
    generation: "DocumentGeneration" = Relationship(back_populates="chunks")
    source_type: SourceType = Field(sa_type=SOURCE_TYPE, nullable=False)
    source_id: int = Field(sa_type=BigInteger, nullable=False)
    chunk_index: int
    # Chunk 0 may have 612 tokens including the title and section. Older
    # chunks lack a measured input count, so their token_count stays null.
    token_count: int | None = None
    source_version_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    content: str = Field(sa_type=Text, nullable=False)
    section: str | None = Field(default=None, sa_type=Text)
    start_offset: int | None = None
    end_offset: int | None = None
