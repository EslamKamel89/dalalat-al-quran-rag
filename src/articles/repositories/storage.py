from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import BigInteger, cast, delete, func, update
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.ingestion.models.jobs import IngestionJobItem
from src.retrieval.models.embeddings import ChunkEmbedding


@dataclass(frozen=True, slots=True)
class ArticleSnapshot:
    article_id: int
    title: str
    last_ingestion_time: datetime
    deleted_at: datetime | None


@dataclass(frozen=True, slots=True)
class IndexingCandidate:
    upstream_id: int
    snapshot: ArticleSnapshot


async def get_indexing_candidates(
    session: AsyncSession,
    *,
    job_id: int,
    after_article_id: int | None,
    limit: int,
    milestone: ArticleIndexingStatus = ArticleIndexingStatus.PENDING,
) -> list[IndexingCandidate]:
    """Fetch a bounded batch of live observations for preparation or chunking.

    SELECT
        a.id,
        a.upstream_id,
        a.name,
        a.last_ingestion_time
    FROM articles AS a
    INNER JOIN ingestion_job_items AS i
        ON i.source_id = a.id
    WHERE i.job_id = :job_id
    AND i.source_type = 'article'
    AND i.upstream_id = a.upstream_id
    AND i.action IS NOT NULL
    AND i.is_missing IS FALSE
    AND a.deleted_at IS NULL
    AND a.indexing_status = :milestone
    AND a.id > :after_article_id  -- omitted for the first batch
    ORDER BY a.id ASC
    LIMIT :limit;
    """
    if milestone not in (ArticleIndexingStatus.PENDING, ArticleIndexingStatus.CLEANED):
        raise ValueError("Expected a preparation or chunking milestone")
    statement = (
        select(
            col(Article.id),
            col(Article.upstream_id),
            col(Article.name),
            col(Article.last_ingestion_time),
        )
        .join(
            IngestionJobItem,
            col(IngestionJobItem.source_id) == col(Article.id),
        )
        .where(
            col(IngestionJobItem.job_id) == job_id,
            col(IngestionJobItem.source_type) == SourceType.ARTICLE,
            col(IngestionJobItem.upstream_id) == col(Article.upstream_id),
            col(IngestionJobItem.action).is_not(None),
            col(IngestionJobItem.is_missing).is_(False),
            col(Article.deleted_at).is_(None),
            # Article 17 remains PENDING after a preparation failure
            # and is selected again. Article 18 is CLEANED and waits
            # for the separate chunking phase.
            col(Article.indexing_status) == milestone,
        )
    )
    # after_article_id is None when fetching the first batch, because we haven't processed any articles yet.
    if after_article_id is not None:
        statement = statement.where(col(Article.id) > after_article_id)
    statement = statement.order_by(col(Article.id).asc()).limit(limit)
    rows = (await session.exec(statement)).all()
    return [
        IndexingCandidate(
            upstream_id=upstream_id,
            snapshot=ArticleSnapshot(
                article_id=article_id,  # type: ignore
                title=title,
                last_ingestion_time=last_ingestion_time,
                deleted_at=None,
            ),
        )
        for article_id, upstream_id, title, last_ingestion_time in rows
    ]


async def get_article_by_upstream_id(
    session: AsyncSession, upstream_id: int
) -> Article | None:
    stmt = select(Article).where(col(Article.upstream_id) == upstream_id)
    return (await session.exec(stmt)).one_or_none()


async def get_generation_chunks(
    session: AsyncSession, generation_id: int
) -> list[DocumentChunk]:
    stmt = (
        select(DocumentChunk)
        .join(
            DocumentGeneration,
            col(DocumentGeneration.id) == col(DocumentChunk.generation_id),
        )
        .where(
            col(DocumentGeneration.id) == generation_id,
            col(DocumentChunk.source_id) == col(DocumentGeneration.source_id),
            col(DocumentChunk.source_type) == col(DocumentGeneration.source_type),
        )
        .order_by(col(DocumentChunk.chunk_index))
    )
    return list((await session.exec(stmt)).all())


async def lock_article_identity(
    session: AsyncSession,
    upstream_id: int,
) -> None:
    # SELECT pg_advisory_xact_lock(:upstream_id);
    statement = select(func.pg_advisory_xact_lock(cast(upstream_id, BigInteger)))

    await session.exec(statement)


async def get_article_for_update(
    session: AsyncSession,
    upstream_id: int,
) -> Article | None:
    statement = (
        select(Article)
        .where(col(Article.upstream_id) == upstream_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    return (await session.exec(statement)).one_or_none()


async def get_article_inventory(
    session: AsyncSession,
) -> dict[int, ArticleSnapshot]:
    statement = select(
        col(Article.upstream_id),
        col(Article.id),
        col(Article.name),
        col(Article.last_ingestion_time),
        col(Article.deleted_at),
    )  # type: ignore

    rows = (await session.exec(statement)).all()

    inventory: dict[int, ArticleSnapshot] = {}

    for upstream_id, article_id, title, ingestion_time, deleted_at in rows:
        if article_id is None:
            raise RuntimeError("Persisted article has no local ID")

        inventory[upstream_id] = ArticleSnapshot(
            article_id=article_id,
            title=title,
            last_ingestion_time=ingestion_time,
            deleted_at=deleted_at,
        )

    return inventory


async def retire_article_chunks(
    session: AsyncSession,
    article: Article,
) -> None:
    if article.id is None:
        raise ValueError("Article must have a persisted local ID")

    article.active_generation_id = None
    article.cleaned_html = None
    await session.flush()

    """
    DELETE FROM chunk_embeddings
    WHERE chunk_id IN (
        SELECT id
        FROM document_chunks
        WHERE source_type = 'article'
        AND source_id = 7
    );
    """
    chunk_ids = select(col(DocumentChunk.id)).where(
        col(DocumentChunk.source_type) == SourceType.ARTICLE,
        col(DocumentChunk.source_id) == article.id,
    )
    await session.exec(
        delete(ChunkEmbedding)
        .where(col(ChunkEmbedding.chunk_id).in_(chunk_ids))
        .execution_options(synchronize_session=False)
    )
    await session.exec(
        delete(DocumentChunk)
        .where(
            col(DocumentChunk.source_type) == SourceType.ARTICLE,
            col(DocumentChunk.source_id) == article.id,
        )
        .execution_options(synchronize_session=False)
    )
    await session.exec(
        update(DocumentGeneration)
        .where(
            col(DocumentGeneration.source_type) == SourceType.ARTICLE,
            col(DocumentGeneration.source_id) == article.id,
            col(DocumentGeneration.status).in_(
                (
                    DocumentGenerationStatus.BUILDING,
                    DocumentGenerationStatus.COMPLETE,
                )
            ),
        )
        .values(status=DocumentGenerationStatus.RETIRED)
        .execution_options(synchronize_session=False)
    )


async def get_incompatible_builds(
    session: AsyncSession, *, model_id: int, after_id: int | None, limit: int
) -> list[tuple[int, int, str, int]]:
    """Lock live, current builds whose registry identity differs from the pin."""
    generation = DocumentGeneration
    statement = (
        select(
            col(Article.id),
            col(Article.upstream_id),
            col(Article.name),
            col(generation.id),
        )
        .join(generation, col(generation.source_id) == col(Article.id))
        .where(
            col(Article.indexing_status) == ArticleIndexingStatus.CHUNKED,
            col(Article.deleted_at).is_(None),
            col(Article.active_generation_id).is_(None),
            col(generation.source_type) == SourceType.ARTICLE,
            col(generation.status) == DocumentGenerationStatus.BUILDING,
            # A restored article may have the same upstream version but a new local timestamp.
            col(generation.source_ingested_at) == col(Article.last_ingestion_time),
            col(generation.source_version_at).is_not_distinct_from(
                col(Article.updated_at)
            ),
            col(generation.embedding_model_id).is_distinct_from(model_id),
        )
    )
    if after_id is not None:
        statement = statement.where(col(Article.id) > after_id)
    statement = (
        statement.order_by(col(Article.id), col(generation.id))
        .limit(limit)
        .with_for_update()
    )
    return [
        (a, u, title, g) for a, u, title, g in (await session.exec(statement)).all()
    ]  # type: ignore
