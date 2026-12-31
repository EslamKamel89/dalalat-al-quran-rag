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
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    add_chunk_embedding,
    resolve_embedding_configuration,
)
from src.ingestion.models.jobs import IngestionJobItem, IngestionMode, IngestionPhase
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.ingestion.repositories.jobs import get_ingestion_job
from src.ingestion.services.embedding import (
    EmbeddingWork,
    has_valid_embedding,
    lock_chunk_embedding,
)
from src.ingestion.services.job_lifecycle import check_cancellation, is_phase_active


async def load_embedding_page(
    session: AsyncSession,
    job_id: int,
    configuration: EmbeddingConfiguration,
    cursor: int,
    limit: int,
    *,
    discover: bool,
    ids: tuple[int, ...] = (),
) -> list[EmbeddingWork[str]]:
    # Discovery starts new work. Storage rechecks ownership for requests already sent.
    local = await lock_embedding_job(
        session, job_id, configuration, storing_results=not discover
    )
    a, g, c = Article, DocumentGeneration, DocumentChunk
    query = (
        select(c, a.upstream_id, a.last_ingestion_time, a.name)
        .select_from(c)
        .join(g, col(g.id) == c.generation_id)
        .join(a, col(a.id) == g.source_id)
        .where(
            col(c.id) > cursor,
            col(a.deleted_at).is_(None),
            col(a.active_generation_id).is_(None),
            a.indexing_status == ArticleIndexingStatus.CHUNKED,
            g.status == DocumentGenerationStatus.BUILDING,
            g.source_type == SourceType.ARTICLE,
            g.embedding_model_id == configuration.id,
            g.source_ingested_at == a.last_ingestion_time,
            col(g.source_version_at).is_not_distinct_from(a.updated_at),
            c.source_type == g.source_type,
            c.source_id == a.id,
            col(c.source_version_at).is_not_distinct_from(a.updated_at),
        )
        .order_by(col(c.id))
        .limit(limit)
        .with_for_update()
    )
    if ids:
        query = query.where(col(c.id).in_(ids))
    rows = (await session.exec(query)).all()
    page: list[EmbeddingWork[str]] = []
    for chunk, upstream_id, ingested_at, title in rows:
        if chunk.id is None:
            raise RuntimeError("Missing persisted chunk ID")
        # The joins verify that chunk 301 belongs to article 17 at this version.
        # Keep only the snapshot needed to recheck it after the request.
        work = EmbeddingWork(
            source_type=chunk.source_type,
            chunk_id=chunk.id,
            generation_id=chunk.generation_id,
            chunk_index=chunk.chunk_index,
            source_id=chunk.source_id,
            upstream_id=upstream_id,
            ingested_at=ingested_at,
            version=chunk.source_version_at,
            context=title,
            section=chunk.section,
            content=chunk.content,
            tokens=chunk.token_count,
        )
        key = (job_id, SourceType.ARTICLE, work.upstream_id)
        item = await session.get(IngestionJobItem, key, with_for_update=True)
        # Job 43 owns a new local item. Job 42's IOQS observation remains unchanged.
        if item is None and local and discover:
            session.add(
                IngestionJobItem(
                    job_id=job_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=work.upstream_id,
                    source_id=work.source_id,
                    title=work.context,
                    local_only=True,
                )
            )
            await session.flush()
        elif (
            item is None
            or item.source_id != work.source_id
            or item.is_missing
            or item.local_only != local
            or (item.action is None) != local
            or item.incompatible_generation_id is not None
        ):
            raise RuntimeError("Conflicting embedding ownership")
        page.append(work)
    return page


async def lock_embedding_job(
    session: AsyncSession,
    job_id: int,
    configuration: EmbeddingConfiguration,
    *,
    storing_results: bool = False,
) -> bool:
    """Lock the pinned EMBED job and return whether its items are local."""
    job = await get_ingestion_job(session, job_id)
    if (
        not is_phase_active(job, IngestionPhase.EMBED)
        or job.embedding_model_id != configuration.id
        or await resolve_embedding_configuration(session, model_id=configuration.id)
        != configuration
    ):
        raise RuntimeError("Inactive or mismatched embedding job")
    # Job 43 may save returned vectors, but cannot activate generation 73
    # or select another window once cancellation is recorded.
    if not storing_results:
        check_cancellation(job)
    return job.mode == IngestionMode.EMBED_ONLY


async def record_embedding_failure(
    session: AsyncSession, job_id: int, work: EmbeddingWork[str]
) -> None:
    if work.source_type != SourceType.ARTICLE:
        raise RuntimeError("Conflicting embedding ownership")
    await set_processing_item_failure(
        session,
        job_id=job_id,
        source_type=SourceType.ARTICLE,
        upstream_id=work.upstream_id,
        phase=IngestionPhase.EMBED,
        failed=True,
        expected_source_id=work.source_id,
    )


async def store_embedding_batch(
    session_factory: SessionFactory,
    job_id: int,
    configuration: EmbeddingConfiguration,
    batch: list[EmbeddingWork[str]],
    vectors: list[list[float]] | None,
) -> None:
    async with session_factory.begin() as session:
        current = set(
            await load_embedding_page(
                session,
                job_id,
                configuration,
                0,
                len(batch),
                discover=False,
                ids=tuple(w.chunk_id for w in batch),
            )
        )
        for index, work in enumerate(batch):
            # A newer local import invalidates 301 even if IOQS kept the same updated_at.
            if work not in current or vectors is None:
                await record_embedding_failure(session, job_id, work)
                continue
            existing = await lock_chunk_embedding(session, work.chunk_id, configuration)
            if existing is None:
                await add_chunk_embedding(
                    session,
                    chunk_id=work.chunk_id,
                    embedding_model_id=configuration.id,
                    values=vectors[index],
                )
            elif not has_valid_embedding(existing, configuration):
                existing.embedding = vectors[index]
