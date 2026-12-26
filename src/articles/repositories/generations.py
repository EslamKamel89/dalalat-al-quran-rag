from sqlalchemy import delete, update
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
from src.embeddings.models.embeddings import ChunkEmbedding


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


async def retire_article_chunks(
    session: AsyncSession,
    article: Article,
) -> None:
    if article.id is None:
        raise ValueError("Article must have a persisted local ID")

    article.active_generation_id = None
    article.cleaned_html = None
    await session.flush()

    await _retire_index_rows(session, article_id=article.id)


async def reset_article_index(
    session: AsyncSession, *, clear_html: bool
) -> tuple[int, int]:
    """Reset article milestones while the caller holds the inventory lock."""
    live = col(Article.deleted_at).is_(None)
    if clear_html:
        # Even a previously skipped placeholder must pass through cleaning again.
        await session.exec(
            update(Article).values(cleaned_html=None, active_generation_id=None)
        )
        await session.exec(
            update(Article)
            .where(live)
            .values(indexing_status=ArticleIndexingStatus.PENDING)
        )
    else:
        # Article 17 keeps its cleaned HTML. Pending and skipped rows stay as they are.
        await session.exec(update(Article).values(active_generation_id=None))
        await session.exec(
            update(Article)
            .where(
                live,
                col(Article.indexing_status).in_(
                    (ArticleIndexingStatus.INDEXED, ArticleIndexingStatus.CHUNKED)
                ),
            )
            .values(indexing_status=ArticleIndexingStatus.CLEANED)
        )
    return await _retire_index_rows(session, article_id=None)


async def _retire_index_rows(
    session: AsyncSession, *, article_id: int | None
) -> tuple[int, int]:
    """Scope every mutation to articles, even when a tag shares local ID 17."""
    chunks = select(col(DocumentChunk.id)).where(
        col(DocumentChunk.source_type) == SourceType.ARTICLE
    )
    generations = update(DocumentGeneration).where(
        col(DocumentGeneration.source_type) == SourceType.ARTICLE,
        col(DocumentGeneration.status).in_(
            (DocumentGenerationStatus.BUILDING, DocumentGenerationStatus.COMPLETE)
        ),
    )
    if article_id is not None:
        chunks = chunks.where(col(DocumentChunk.source_id) == article_id)
        generations = generations.where(col(DocumentGeneration.source_id) == article_id)

    deleted_vectors = await session.exec(
        delete(ChunkEmbedding)
        .where(col(ChunkEmbedding.chunk_id).in_(chunks))
        .execution_options(synchronize_session=False)
    )
    deleted_chunks = await session.exec(
        delete(DocumentChunk)
        .where(col(DocumentChunk.id).in_(chunks))
        .execution_options(synchronize_session=False)
    )
    await session.exec(
        generations.values(status=DocumentGenerationStatus.RETIRED).execution_options(
            synchronize_session=False
        )
    )
    return deleted_chunks.rowcount, deleted_vectors.rowcount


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
