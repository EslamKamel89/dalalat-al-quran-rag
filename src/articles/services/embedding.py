import asyncio
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import async_sessionmaker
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
from src.articles.repositories.storage import (
    get_article_for_update,
    lock_article_identity,
)
from src.articles.services.chunking import build_embedding_input
from src.articles.services.passages import (
    HEADING_TAGS,
    PASSAGE_SEPARATOR,
    extract_passages,
    get_metadata,
)
from src.articles.services.tokenization import count_tokens
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.models.jobs import IngestionJobItem, IngestionMode, IngestionPhase
from src.ingestion.repositories.jobs import get_article_job, set_processing_item_failure
from src.ingestion.services.jobs import is_phase_active
from src.retrieval.clients.embeddings import (
    EmbedBatch,
    EmbeddingResponseError,
    EmbeddingResult,
)
from src.retrieval.models.embeddings import ChunkEmbedding
from src.retrieval.repositories.embeddings import (
    EmbeddingConfiguration,
    add_chunk_embedding,
    resolve_embedding_configuration,
    validate_vector,
)

SessionFactory = async_sessionmaker[AsyncSession]


@dataclass(frozen=True, slots=True, repr=False)
class EmbeddingWork:
    chunk_id: int
    generation_id: int
    chunk_index: int
    article_id: int
    upstream_id: int
    ingested_at: datetime
    version: datetime | None
    title: str
    section: str | None
    content: str
    tokens: int | None


async def embed_articles(
    session_factory: SessionFactory,
    *,
    job_id: int,
    settings: Settings,
    configuration: EmbeddingConfiguration,
    embed_batch: EmbedBatch
) -> None:
    """Store vectors and publish only complete generations for this pinned job."""
    # 	Maximum texts per API request
    size = settings.embedding_batch_size
    # Maximum chunks fetched in one processing window
    capacity = size * settings.embedding_concurrency
    # 	Last examined database chunk ID
    cursor = 0
    # 	Chunks requiring new embeddings and their prepared text
    pending = []
    while True:
        # 1. Job 43 can combine chunk 301 from article 17 with 407 from 18.
        async with session_factory.begin() as session:
            page: list[EmbeddingWork] = await _embedding_page(
                session,
                job_id,
                configuration,
                cursor,
                capacity - len(pending),
                discover=True,
            )
            for work in page:
                cursor = work.chunk_id
                if await _valid_embedding(session, work.chunk_id, configuration):
                    continue
                text = build_embedding_input(
                    input_format_version=configuration.input_format_version,
                    article_title=work.title,
                    section=work.section,
                    content=work.content,
                )
                tokens = count_tokens(text, encoding=configuration.encoding)
                if (
                    not work.content.strip()
                    or tokens != work.tokens
                    or tokens > configuration.max_input_tokens
                ):
                    await _embedding_failure(session, job_id, work)
                    continue
                pending.append((work, text))
        if not page:
            return
        # 2. Release PostgreSQL locks before sending at most one window.
        batches = [pending[i : i + size] for i in range(0, len(pending), size)]
        results = await asyncio.gather(
            *(
                _request_vectors(
                    embed_batch, [text for _, text in batch], configuration.dimensions
                )
                for batch in batches
            ),
            return_exceptions=True
        )
        # 3. Request-local indices never cross batches, even if batch 2 finished first.
        for batch, vectors in zip(batches, results, strict=True):
            if isinstance(vectors, BaseException):
                raise vectors
            await _store_batch(
                session_factory,
                job_id,
                configuration,
                [work for work, _ in batch],
                vectors,
            )
        pr(
            {"job_id": job_id, "chunks": len(pending), "batches": len(batches)},
            "ArticleIngestion.embed_articles",
        )
        # 4. Include cached work. Job 44 can publish 73 after job 43 rolled back.
        for work in {w.generation_id: w for w in page}.values():
            await _activate_generation(session_factory, job_id, configuration, work)
        pending.clear()


async def _embedding_page(
    session: AsyncSession,
    job_id: int,
    configuration: EmbeddingConfiguration,
    cursor: int,
    limit: int,
    *,
    discover: bool,
    ids: tuple[int, ...] = ()
) -> list[EmbeddingWork]:
    local = await _lock_embedding_job(session, job_id, configuration)
    a, g, c = Article, DocumentGeneration, DocumentChunk
    query = (
        select(
            c.id,
            g.id,
            c.chunk_index,
            a.id,
            a.upstream_id,
            a.last_ingestion_time,
            a.updated_at,
            a.name,
            c.section,
            c.content,
            c.token_count,
        )  # type: ignore
        .select_from(c)
        .join(g, g.id == c.generation_id)
        .join(a, a.id == g.source_id)
        .where(
            c.id > cursor,  # type: ignore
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
        .order_by(c.id)
        .limit(limit)
        .with_for_update()
    )
    if ids:
        query = query.where(col(c.id).in_(ids))
    rows = (await session.exec(query)).all()
    page = []
    for row in rows:
        work = EmbeddingWork(*row)
        key = (job_id, SourceType.ARTICLE, work.upstream_id)
        item = await session.get(IngestionJobItem, key, with_for_update=True)
        # Job 43 owns a new local item. Job 42's IOQS observation remains unchanged.
        if item is None and local and discover:
            session.add(
                IngestionJobItem(
                    job_id=job_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=work.upstream_id,
                    source_id=work.article_id,
                    title=work.title,
                    local_only=True,
                )
            )
            await session.flush()
        elif (
            item is None
            or item.source_id != work.article_id
            or item.is_missing
            or item.local_only != local
            or (item.action is None) != local
            or item.incompatible_generation_id is not None
        ):
            raise RuntimeError("Conflicting embedding ownership")
        page.append(work)
    return page


async def _valid_embedding(
    session: AsyncSession, chunk_id: int, configuration: EmbeddingConfiguration
) -> bool:
    existing = await session.get(
        ChunkEmbedding, (chunk_id, configuration.id), with_for_update=True
    )
    if existing is None:
        return False
    try:
        validate_vector(existing.embedding, configuration.dimensions)
    except ValueError:
        return False
    return True


async def _request_vectors(
    embed_batch: EmbedBatch, texts: list[str], dimensions: int
) -> list[list[float]] | None:
    try:
        results = await embed_batch(texts)
    except (TimeoutError, EmbeddingResponseError):
        return None
    if not isinstance(results, list) or len(results) != len(texts):
        return None
    ordered = {}
    for result in results:
        if (
            not isinstance(result, EmbeddingResult)
            or type(result.index) is not int
            or result.index in ordered
            or not 0 <= result.index < len(texts)
            or not isinstance(result.vector, list)
            or any(type(v) not in (int, float) for v in result.vector)
        ):
            return None
        try:
            ordered[result.index] = validate_vector(result.vector, dimensions)
        except (ValueError, OverflowError):
            return None
    return [ordered[i] for i in range(len(texts))]


async def _embedding_failure(
    session: AsyncSession, job_id: int, work: EmbeddingWork
) -> None:
    await set_processing_item_failure(
        session,
        job_id=job_id,
        source_type=SourceType.ARTICLE,
        upstream_id=work.upstream_id,
        phase=IngestionPhase.EMBED,
        failed=True,
        expected_source_id=work.article_id,
    )


async def _store_batch(
    session_factory: SessionFactory,
    job_id: int,
    configuration: EmbeddingConfiguration,
    batch: list[EmbeddingWork],
    vectors: list[list[float]] | None,
) -> None:
    async with session_factory.begin() as session:
        current = set(
            await _embedding_page(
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
                await _embedding_failure(session, job_id, work)
                continue
            if await _valid_embedding(session, work.chunk_id, configuration):
                continue
            existing = await session.get(
                ChunkEmbedding, (work.chunk_id, configuration.id)
            )
            if existing is None:
                await add_chunk_embedding(
                    session,
                    chunk_id=work.chunk_id,
                    embedding_model_id=configuration.id,
                    values=vectors[index],
                )
            else:
                existing.embedding = vectors[index]


async def _lock_embedding_job(
    session: AsyncSession, job_id: int, configuration: EmbeddingConfiguration
) -> bool:
    """Lock the pinned EMBED job and return whether its items are local."""
    job = await get_article_job(session, job_id)
    if (
        not is_phase_active(job, IngestionPhase.EMBED)
        or job.embedding_model_id != configuration.id
        or await resolve_embedding_configuration(session, model_id=configuration.id)
        != configuration
    ):
        raise RuntimeError("Inactive or mismatched embedding job")
    return job.mode == IngestionMode.EMBED_ONLY


async def _activate_generation(
    session_factory: SessionFactory,
    job_id: int,
    configuration: EmbeddingConfiguration,
    work: EmbeddingWork,
) -> None:
    """Commit the publication pointer, generation and item outcome together."""
    async with session_factory.begin() as session:
        local = await _lock_embedding_job(session, job_id, configuration)
        item = await session.get(
            IngestionJobItem,
            (job_id, SourceType.ARTICLE, work.upstream_id),
            with_for_update=True,
        )
        if (
            item is None
            or item.source_id != work.article_id
            or item.is_missing
            or item.local_only != local
            or (item.action is None) != local
            or item.incompatible_generation_id is not None
            or item.failed_phase not in (None, IngestionPhase.EMBED)
        ):
            raise RuntimeError("Conflicting publication ownership")
        await lock_article_identity(session, work.upstream_id)
        article = await get_article_for_update(session, work.upstream_id)
        generation = await session.get(
            DocumentGeneration, work.generation_id, with_for_update=True
        )
        # A restored article 17 can retain version but never the old ingested_at.
        if (
            article is None
            or article.id != work.article_id
            or article.deleted_at is not None
            or article.name != work.title
            or article.last_ingestion_time != work.ingested_at
            or article.updated_at != work.version
            or article.indexing_status != ArticleIndexingStatus.CHUNKED
            or article.active_generation_id is not None
            or generation is None
            or generation.source_type != SourceType.ARTICLE
            or generation.source_id != work.article_id
            or generation.source_ingested_at != work.ingested_at
            or generation.source_version_at != work.version
            or generation.embedding_model_id != configuration.id
            or generation.status != DocumentGenerationStatus.BUILDING
            or generation.completed_at is not None
        ):
            await _embedding_failure(session, job_id, work)
            return

        # A long generation may span windows. Validate once its last eligible
        # chunk has reached storage, including cached vectors on a retry.
        later = (
            select(DocumentChunk.id)
            .where(
                DocumentChunk.generation_id == work.generation_id,
                DocumentChunk.id > work.chunk_id,  # type: ignore
                DocumentChunk.source_id == work.article_id,
                DocumentChunk.source_type == SourceType.ARTICLE,
                col(DocumentChunk.source_version_at).is_not_distinct_from(work.version),
            )
            .limit(1)
        )
        if (await session.exec(later)).first() is not None:
            return
        if not await _complete_vectors(
            session, generation, configuration, work, article.cleaned_html
        ):
            await _embedding_failure(session, job_id, work)
            return
        # Generation 73 becomes visible at the same commit as article 17's INDEXED milestone.
        generation.status = DocumentGenerationStatus.COMPLETE
        generation.completed_at = datetime.now(UTC)
        article.active_generation_id = work.generation_id
        article.indexing_status = ArticleIndexingStatus.INDEXED
        await set_processing_item_failure(
            session,
            job_id=job_id,
            source_type=SourceType.ARTICLE,
            upstream_id=work.upstream_id,
            phase=IngestionPhase.EMBED,
            failed=False,
            expected_source_id=work.article_id,
        )
    pr(
        {"job_id": job_id, "generation_id": work.generation_id},
        "ArticleIngestion.activate_generation",
    )


async def _complete_vectors(
    session: AsyncSession,
    generation: DocumentGeneration,
    configuration: EmbeddingConfiguration,
    work: EmbeddingWork,
    cleaned_html: str | None,
) -> bool:
    expected = generation.expected_chunk_count
    if expected <= 0 or generation.persisted_chunk_count != expected:
        return False
    # Filter only by generation so a foreign chunk cannot hide behind an ownership filter.
    chunks = (
        await session.exec(
            select(DocumentChunk)
            .where(DocumentChunk.generation_id == work.generation_id)
            .order_by(DocumentChunk.chunk_index)  # type: ignore
            .with_for_update()
        )
    ).all()
    candidate = next((c for c in chunks if c.id == work.chunk_id), None)
    if (
        len(chunks) != expected
        or candidate is None
        or candidate.chunk_index != work.chunk_index
        or candidate.content != work.content
        or candidate.section != work.section
        or candidate.token_count != work.tokens
    ):
        return False
    # Chunk 0 can change from نص to حق without changing its token count.
    # Rebuild the readable source once, independent of today's chunk size.
    passages = extract_passages(cleaned_html or "")
    readable = PASSAGE_SEPARATOR.join(p.page_content for p in passages)
    headings = [
        get_metadata(p)
        for p in passages
        if get_metadata(p)["element_type"] in HEADING_TAGS
    ]
    boundaries = [h["start_offset"] for h in headings]
    previous_end = 0
    for index, chunk in enumerate(chunks):
        if (
            chunk.chunk_index != index
            or chunk.source_type != SourceType.ARTICLE
            or chunk.source_id != work.article_id
            or chunk.source_version_at != work.version
            or not chunk.content.strip()
            or chunk.start_offset is None
            or chunk.start_offset < 0
            or chunk.end_offset != chunk.start_offset + len(chunk.content)
            or chunk.end_offset <= previous_end  # type: ignore
            or readable[previous_end : chunk.start_offset].strip()
            or readable[chunk.start_offset : chunk.end_offset] != chunk.content
        ):
            return False
        section = bisect_right(boundaries, chunk.start_offset)
        if (
            section < len(boundaries) and boundaries[section] < chunk.end_offset  # type: ignore
        ) or chunk.section != (headings[section - 1]["section"] if section else None):
            return False
        previous_end = chunk.end_offset
        text = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=work.title,
            section=chunk.section,
            content=chunk.content,
        )
        if (
            chunk.token_count != count_tokens(text, encoding=configuration.encoding)
            or chunk.token_count > configuration.max_input_tokens  # type: ignore
            or not await _valid_embedding(session, chunk.id, configuration)  # type: ignore
        ):
            return False
    return not readable[previous_end:].strip()
