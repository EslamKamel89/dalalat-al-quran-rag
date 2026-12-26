"""Read retained article builds without loading vector values into panel queries."""

from datetime import datetime
from typing import cast

import sqlalchemy as sa
from sqlalchemy import ColumnElement, Text, func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.schemas.dashboard import ChunkPage, GenerationPage, InputSource
from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    SourceType,
)
from src.articles.repositories.dashboard import PAGE_SIZE, Projection, read_mappings
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel


def article_build(article_id: int) -> tuple[ColumnElement[bool], ...]:
    return (
        col(DocumentGeneration.source_type) == SourceType.ARTICLE,
        col(DocumentGeneration.source_id) == article_id,
    )


def owned_chunks(article_id: int) -> tuple[ColumnElement[bool], ...]:
    # A tag chunk pointing to article generation 73 must not appear under article 42.
    return (
        *article_build(article_id),
        col(DocumentChunk.source_type) == SourceType.ARTICLE,
        col(DocumentChunk.source_id) == article_id,
    )


async def read_index_page(
    session: AsyncSession,
    article_id: int,
    generation: int | None,
    part: int,
) -> GenerationPage | ChunkPage | None:
    if part > (2**63 - 1) // PAGE_SIZE:
        return None
    g, c, e, m = DocumentGeneration, DocumentChunk, ChunkEmbedding, EmbeddingModel
    offset = (part - 1) * PAGE_SIZE
    if generation is None:
        versions = (
            select(g, m)
            .outerjoin(m, col(m.id) == g.embedding_model_id)
            .where(*article_build(article_id))
            .order_by(col(g.id).desc())
        )
        builds = (
            await session.exec(versions.offset(offset).limit(PAGE_SIZE + 1))
        ).all()
        if not builds and part > 1:
            return None
        return {
            "rows": builds[:PAGE_SIZE],
            "more": len(builds) > PAGE_SIZE,
            "part": part,
            "build": None,
            "embeddings": {},
        }

    # An empty build is valid, but article 42 cannot open article 17's build.
    check = select(g).where(*article_build(article_id), col(g.id) == generation)
    build = (await session.exec(check)).one_or_none()
    if build is None:
        return None
    query = (
        select(c)
        .join(g, col(g.id) == c.generation_id)
        .where(*owned_chunks(article_id), col(g.id) == generation)
        .order_by(col(c.chunk_index))
    )
    result = (await session.exec(query.offset(offset).limit(PAGE_SIZE + 1))).all()
    if not result and part > 1:
        return None
    rows = result[:PAGE_SIZE]
    embeddings: dict[int, list[tuple[EmbeddingModel, int]]] = {}
    if rows:
        # Paginate chunks first. Two models for chunk 91 stay together, and
        # chunk 92 remains visible even if it has no stored vectors.
        metadata = (
            select(e.chunk_id, m, func.vector_dims(e.embedding))
            .select_from(e)
            .join(m, col(m.id) == e.embedding_model_id)
            .where(col(e.chunk_id).in_([row.id for row in rows]))
            .order_by(col(e.chunk_id), col(m.id))
        )
        for chunk_id, model, dimensions in (await session.exec(metadata)).all():
            embeddings.setdefault(chunk_id, []).append((model, dimensions))
    return {
        "rows": rows,
        "more": len(result) > PAGE_SIZE,
        "part": part,
        "build": build,
        "embeddings": embeddings,
    }


async def read_input_source(
    session: AsyncSession,
    article_id: int,
    generation_id: int,
    chunk_id: int,
) -> InputSource | None:
    if max(article_id, generation_id, chunk_id) >= 2**63:
        return None
    # A failed build can still have a preview before any vector exists.
    a, g, c = Article, DocumentGeneration, DocumentChunk
    chunk_version: sa.ColumnElement[datetime | None] = col(c.source_version_at).label(
        "chunk_version"
    )
    query = (
        Projection(
            col(a.name),
            col(a.updated_at),
            col(a.last_ingestion_time),
            col(g.embedding_model_id),
            col(g.source_ingested_at),
            col(g.source_version_at),
            chunk_version,
            col(c.section),
            col(c.content),
            col(c.token_count),
        )
        .select_from(a)
        .join(g, col(g.source_id) == a.id)
        .join(c, col(c.generation_id) == g.id)
        .where(
            *owned_chunks(article_id),
            col(a.id) == article_id,
            col(g.id) == generation_id,
            col(c.id) == chunk_id,
        )
    )
    row = (await read_mappings(session, query)).one_or_none()
    return cast(InputSource, dict(row)) if row is not None else None


async def read_vector(
    session: AsyncSession,
    article_id: int,
    generation_id: int,
    chunk_id: int,
    model_id: int,
) -> str | None:
    if max(article_id, generation_id, chunk_id, model_id) >= 2**63:
        return None
    # Check the actual chunk/model pair, including older generations without a pin.
    query = (
        select(sa.cast(ChunkEmbedding.embedding, Text))
        .select_from(Article)
        .join(DocumentGeneration, col(DocumentGeneration.source_id) == Article.id)
        .join(DocumentChunk, col(DocumentChunk.generation_id) == DocumentGeneration.id)
        .join(ChunkEmbedding, col(ChunkEmbedding.chunk_id) == DocumentChunk.id)
        .join(
            EmbeddingModel, col(EmbeddingModel.id) == ChunkEmbedding.embedding_model_id
        )
        .where(
            *owned_chunks(article_id),
            col(Article.id) == article_id,
            col(DocumentGeneration.id) == generation_id,
            col(DocumentChunk.id) == chunk_id,
            col(EmbeddingModel.id) == model_id,
        )
    )
    return (await session.exec(query)).one_or_none()
