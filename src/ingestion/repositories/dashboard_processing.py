"""Current state of articles that still match a job's saved identities."""

from dataclasses import dataclass

from sqlalchemy import and_, func, true
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.ingestion.models.jobs import IngestionJobItem
from src.embeddings.models.embeddings import ChunkEmbedding


@dataclass(frozen=True, slots=True)
class ArticleProcessing:
    matched: int
    indexing: dict[ArticleIndexingStatus, int]
    examples: dict[ArticleIndexingStatus, int]
    cleaned: int
    generations: dict[DocumentGenerationStatus, int]
    active: int
    inactive: int
    expected: int
    persisted: int
    chunks: int
    measured: int
    tokens: int | None
    vectors: int | None


async def read_article_processing(
    session: AsyncSession,
    job_id: int,
    model_id: int | None,
) -> ArticleProcessing:
    # Job 42 saved local #17 for upstream #701. If #701 returns as local
    # #38, neither that article nor its generations belong in this view.
    item = IngestionJobItem
    matched = (
        select(
            Article.id,
            Article.indexing_status,
            Article.active_generation_id,
            col(Article.cleaned_html).is_not(None).label("cleaned"),
        )
        .join(item, col(item.source_id) == Article.id)
        .where(
            col(item.job_id) == job_id,
            col(item.source_type) == SourceType.ARTICLE,
            col(item.upstream_id) == Article.upstream_id,
        )
        .subquery()
    )
    # One inspection link per status keeps this overview bounded.
    articles = Select[ArticleIndexingStatus, int, int, int](
        matched.c.indexing_status,
        func.count(),
        func.count().filter(matched.c.cleaned),
        func.min(matched.c.id),
    ).group_by(matched.c.indexing_status)
    indexing = {state: 0 for state in ArticleIndexingStatus}
    examples: dict[ArticleIndexingStatus, int] = {}
    cleaned = 0
    for state, count, available, article_id in await session.exec(articles):
        indexing[state] = count
        examples[state] = article_id
        cleaned += available

    # Count every retained generation once, before joining its chunks.
    # With model #2 pinned, only #2 builds contribute to the chunk totals.
    g = DocumentGeneration
    scope = col(g.embedding_model_id) == model_id if model_id is not None else true()
    builds = (
        Select[DocumentGenerationStatus, int, int, int | None, int | None](
            col(g.status),
            func.count(),
            func.count().filter(col(g.id) == matched.c.active_generation_id),
            func.sum(col(g.expected_chunk_count)).filter(scope),
            func.sum(col(g.persisted_chunk_count)).filter(scope),
        )
        .select_from(g)
        .join(matched, matched.c.id == col(g.source_id))
        .where(col(g.source_type) == SourceType.ARTICLE)
        .group_by(col(g.status))
    )
    generations = {state: 0 for state in DocumentGenerationStatus}
    active = expected = persisted = 0
    for status, count, selected, planned, saved in await session.exec(builds):
        generations[status] = count
        active += selected
        expected += planned or 0
        persisted += saved or 0

    # Chunk #91 may have two vectors. Joining on both keys counts it once,
    # including when its only vector belongs to a different model.
    c, e = DocumentChunk, ChunkEmbedding
    rows = (
        Select[int, int, int | None, int](
            func.count(),
            func.count(col(c.token_count)),
            func.sum(col(c.token_count)),
            func.count(col(e.chunk_id)),
        )
        .select_from(c)
        .join(g, col(g.id) == c.generation_id)
        .join(matched, matched.c.id == col(g.source_id))
        .outerjoin(
            e, and_(col(e.chunk_id) == c.id, col(e.embedding_model_id) == model_id)
        )
        .where(
            col(g.source_type) == SourceType.ARTICLE,
            scope,
            col(c.source_type) == SourceType.ARTICLE,
            col(c.source_id) == g.source_id,
        )
    )
    chunks, measured, tokens, vectors = (await session.exec(rows)).one()
    return ArticleProcessing(
        matched=sum(indexing.values()),
        indexing=indexing,
        examples=examples,
        cleaned=cleaned,
        generations=generations,
        active=active,
        inactive=sum(generations.values()) - active,
        expected=expected,
        persisted=persisted,
        chunks=chunks,
        measured=measured,
        tokens=tokens,
        vectors=vectors if model_id is not None else None,
    )
