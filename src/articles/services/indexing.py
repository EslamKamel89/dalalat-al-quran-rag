from datetime import UTC, datetime
from time import perf_counter

from bs4.exceptions import ParserRejectedMarkup
from langchain_core.documents import Document
from sqlalchemy.ext.asyncio import async_sessionmaker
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
    IndexingCandidate,
    get_article_by_upstream_id,
    get_article_for_update,
    get_indexing_candidates,
    lock_article_identity,
)
from src.articles.services.chunking import ArticleChunk, chunk_article
from src.articles.services.cleaning import CleanArticle, clean_article_html
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    validate_article_snapshot,
)
from src.articles.services.passages import extract_passages, get_metadata
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.repositories.jobs import get_article_job, set_processing_item_failure
from src.ingestion.services.jobs import is_phase_active
from src.retrieval.repositories.embeddings import EmbeddingConfiguration

SessionFactory = async_sessionmaker[AsyncSession]


async def prepare_articles(
    session_factory: SessionFactory,
    *,
    job_id: int,
    settings: Settings,
) -> None:
    """Prepare all eligible articles during run_ingestion's PREPARE phase."""
    after_article_id = None
    while True:
        # Job 42 selects local IDs 17 and 18, including unchanged PENDING rows.
        async with session_factory.begin() as session:
            await _require_preparation(session, job_id)
            candidates: list[IndexingCandidate] = await get_indexing_candidates(
                session,
                job_id=job_id,
                after_article_id=after_article_id,
                limit=settings.indexing_batch_size,
            )
        if not candidates:
            return

        for candidate in candidates:
            await _prepare_article(session_factory, job_id=job_id, candidate=candidate)
        # Even if 18 failed cleaning, after_article_id=18 lets 19 run this pass.
        after_article_id = candidates[-1].snapshot.article_id
        pr(
            {
                "job_id": job_id,
                "batch_size": len(candidates),
                "after_article_id": after_article_id,
            },
            "ArticleIndex.prepare_articles",
        )


async def _require_preparation(session: AsyncSession, job_id: int) -> None:
    job = await get_article_job(session, job_id)
    if not is_phase_active(job, IngestionPhase.PREPARE):
        raise RuntimeError("Job is no longer eligible for preparation")


async def _load_article_for_indexing(
    session_factory: SessionFactory,
    candidate: IndexingCandidate,
    *,
    milestone: ArticleIndexingStatus = ArticleIndexingStatus.PENDING,
) -> Article | None:
    """Load the article if its snapshot and indexing eligibility remain valid."""
    async with session_factory.begin() as session:
        article = await get_article_by_upstream_id(
            session,
            candidate.upstream_id,
        )
        if article is None:
            return None
        try:
            validate_article_snapshot(
                article,
                candidate.snapshot,
            )
        except ArticleSnapshotConflict:
            return None
        if article.deleted_at is not None:
            return None

        # Article 17 was PENDING at discovery. If article.indexing_status
        # is now CLEANED, return None and avoid preparing it twice.
        if article.indexing_status != milestone:
            return None

        return article


async def _persist_skipped_article(
    session_factory: SessionFactory,
    *,
    job_id: int,
    candidate: IndexingCandidate,
    cleaned: CleanArticle,
) -> bool:
    """Persist sanitized HTML for a current, non-indexable article."""
    if cleaned.indexable:
        raise ValueError("Cannot skip indexable article content")
    return await _persist_preparation(
        session_factory, job_id=job_id, candidate=candidate, cleaned=cleaned
    )


async def _persist_preparation(
    session_factory: SessionFactory,
    *,
    job_id: int,
    candidate: IndexingCandidate,
    cleaned: CleanArticle | None,
) -> bool:
    """Commit a current result, or record a cleaning failure when cleaned is None."""
    async with session_factory.begin() as session:
        await _require_preparation(session, job_id)
        await lock_article_identity(
            session,
            candidate.upstream_id,
        )
        article = await get_article_for_update(
            session,
            candidate.upstream_id,
        )

        if article is None:
            return False
        try:
            validate_article_snapshot(
                article,
                candidate.snapshot,
            )
        except ArticleSnapshotConflict:
            return False

        if article.deleted_at is not None:
            return False
        # Article 17 was PENDING when cleaning started. If its locked
        # row is now SKIPPED or CLEANED, return False and preserve
        # the result that was already committed.
        if article.indexing_status != ArticleIndexingStatus.PENDING:
            return False
        if article.active_generation_id is not None:
            raise RuntimeError("Cannot prepare an article with an active generation")
        # For 17, cleaned.html retains all sanitized paragraphs. A failed
        # cleaner returns no result, so 18 stays PENDING for a later retry.
        if cleaned is not None:
            article.cleaned_html = cleaned.html
            article.indexing_status = (
                ArticleIndexingStatus.CLEANED
                if cleaned.indexable
                else ArticleIndexingStatus.SKIPPED
            )
        await set_processing_item_failure(
            session,
            job_id=job_id,
            source_type=SourceType.ARTICLE,
            upstream_id=candidate.upstream_id,
            phase=IngestionPhase.PREPARE,
            failed=cleaned is None,
            expected_source_id=candidate.snapshot.article_id,
        )

    return True


async def _prepare_article(
    session_factory: SessionFactory,
    *,
    job_id: int,
    candidate: IndexingCandidate,
) -> None:
    """Clean outside the read transaction and commit only a current result."""
    title = "ArticleIndex.prepare_article"
    started_at = perf_counter()
    pr(
        {
            "status": "started",
            "job_id": job_id,
            "article_id": candidate.snapshot.article_id,
            "upstream_id": candidate.upstream_id,
        },
        title,
    )
    article = await _load_article_for_indexing(session_factory, candidate)
    if article is None:
        pr(
            {
                "status": "skipped",
                "job_id": job_id,
                "article_id": candidate.snapshot.article_id,
                "upstream_id": candidate.upstream_id,
                "reason": "stale_or_ineligible",
            },
            title,
        )
        return
    # Only content errors are item failures. Database, configuration and
    # unexpected cleaner failures must stop the job rather than skip a corpus.
    try:
        cleaned = clean_article_html(article.description)
    except (ValueError, ParserRejectedMarkup) as exc:
        persisted = await _persist_preparation(
            session_factory, job_id=job_id, candidate=candidate, cleaned=None
        )
        pr(
            {
                "job_id": job_id,
                "article_id": article.id,
                "error_type": type(exc).__name__,
                "status": "failed" if persisted else "stale_or_ineligible",
            },
            title,
        )
        return

    if cleaned.indexable:
        persisted = await _persist_preparation(
            session_factory, job_id=job_id, candidate=candidate, cleaned=cleaned
        )
    else:
        persisted = await _persist_skipped_article(
            session_factory, job_id=job_id, candidate=candidate, cleaned=cleaned
        )
    outcome = "cleaned" if cleaned.indexable else "skipped"
    pr(
        {
            "job_id": job_id,
            "article_id": article.id,
            "status": outcome if persisted else "stale_or_ineligible",
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )


async def chunk_articles(
    session_factory: SessionFactory,
    *,
    job_id: int,
    settings: Settings,
    configuration: EmbeddingConfiguration,
) -> None:
    """Build inactive generations during run_ingestion's CHUNK phase."""
    after_article_id = None
    while True:
        # Job 42 includes unchanged CLEANED article 17, but not SKIPPED 18.
        async with session_factory.begin() as session:
            await _require_chunking(session, job_id, configuration)
            candidates = await get_indexing_candidates(
                session,
                job_id=job_id,
                after_article_id=after_article_id,
                limit=settings.indexing_batch_size,
                milestone=ArticleIndexingStatus.CLEANED,
            )
        if not candidates:
            return

        for candidate in candidates:
            article = await _load_article_for_indexing(
                session_factory, candidate, milestone=ArticleIndexingStatus.CLEANED
            )
            if article is None:
                continue
            # Split the stored HTML after closing the read transaction. An oversized
            # prefix on article 17 must not block the rest of job 42.
            try:
                chunks = _chunk_prepared_article(
                    cleaned_html=article.cleaned_html or "",
                    candidate=candidate,
                    settings=settings,
                    configuration=configuration,
                )
            except (ValueError, ParserRejectedMarkup) as exc:
                chunks = None
                pr(
                    {
                        "job_id": job_id,
                        "article_id": article.id,
                        "error_type": type(exc).__name__,
                    },
                    "ArticleIndex.chunk_articles.content_error",
                )

            persisted = await _persist_chunk_result(
                session_factory,
                job_id=job_id,
                candidate=candidate,
                loaded=article,
                configuration=configuration,
                chunks=chunks,
            )
            pr(
                {
                    "job_id": job_id,
                    "article_id": article.id,
                    "persisted": persisted,
                    "chunk_count": len(chunks) if chunks else 0,
                },
                "ArticleIndex.chunk_articles",
            )
        # The next page starts after 17 even if its milestone stayed CLEANED.
        after_article_id = candidates[-1].snapshot.article_id


async def _require_chunking(
    session: AsyncSession, job_id: int, configuration: EmbeddingConfiguration
) -> None:
    job = await get_article_job(session, job_id)
    if (
        not is_phase_active(job, IngestionPhase.CHUNK)
        or job.embedding_model_id != configuration.id
    ):
        raise RuntimeError("Inactive chunking job or mismatched model pin")


async def _persist_chunk_result(
    session_factory: SessionFactory,
    *,
    job_id: int,
    candidate: IndexingCandidate,
    loaded: Article,
    configuration: EmbeddingConfiguration,
    chunks: list[ArticleChunk] | None,
) -> bool:
    """Commit one build or one content failure only while the source is current."""
    async with session_factory.begin() as session:
        await _require_chunking(session, job_id, configuration)
        await lock_article_identity(session, candidate.upstream_id)
        article = await get_article_for_update(session, candidate.upstream_id)
        if article is None:
            return False
        try:
            validate_article_snapshot(article, candidate.snapshot)
        except ArticleSnapshotConflict:
            return False

        # Restoration can reuse updated_at. The snapshot above also checks
        # last_ingestion_time, while a duplicate finisher sees CHUNKED here.
        if (
            article.deleted_at is not None
            or article.indexing_status != ArticleIndexingStatus.CLEANED
            or article.updated_at != loaded.updated_at
            or article.cleaned_html != loaded.cleaned_html
        ):
            return False
        if article.active_generation_id is not None:
            raise RuntimeError("Cannot chunk an article with an active generation")

        if chunks is not None:
            await _store_chunk_generation(session, article, configuration, chunks)
            article.indexing_status = ArticleIndexingStatus.CHUNKED
        # No chunks after a content error means article 17 stays CLEANED.
        # The item update verifies the job observation before this transaction commits.
        await set_processing_item_failure(
            session,
            job_id=job_id,
            source_type=SourceType.ARTICLE,
            upstream_id=candidate.upstream_id,
            phase=IngestionPhase.CHUNK,
            failed=chunks is None,
            expected_source_id=candidate.snapshot.article_id,
        )
    return True


async def _store_chunk_generation(
    session: AsyncSession,
    article: Article,
    configuration: EmbeddingConfiguration,
    chunks: list[ArticleChunk],
) -> None:
    if article.id is None or not chunks:
        raise ValueError("Expected a persisted article and nonempty chunk list")
    # Generation 73 holds article 17's current local and upstream versions.
    # Only a later publication transaction may assign active_generation_id.
    generation = DocumentGeneration(
        source_type=SourceType.ARTICLE,
        source_id=article.id,
        source_version_at=article.updated_at,
        source_ingested_at=article.last_ingestion_time,
        embedding_model_id=configuration.id,
        status=DocumentGenerationStatus.BUILDING,
        expected_chunk_count=len(chunks),
        persisted_chunk_count=0,
        created_at=datetime.now(UTC),
    )
    session.add(generation)
    await session.flush()
    if generation.id is None:
        raise RuntimeError("Missing generation ID")
    for index, chunk in enumerate(chunks):
        if (
            chunk.source_id != article.id
            or chunk.upstream_id != article.upstream_id
            or chunk.chunk_index != index
        ):
            raise ValueError("Unexpected chunk ownership or order")
        # chunk.content preserves citation text. Only token_count includes the prefix.
        session.add(
            DocumentChunk(
                generation_id=generation.id,
                source_type=SourceType.ARTICLE,
                source_id=article.id,
                source_version_at=article.updated_at,
                chunk_index=index,
                content=chunk.content,
                section=chunk.section,
                token_count=chunk.token_count,
                start_offset=chunk.start_offset,
                end_offset=chunk.end_offset,
            )
        )
    await session.flush()
    generation.persisted_chunk_count = len(chunks)


def _chunk_prepared_article(
    *,
    cleaned_html: str,
    candidate: IndexingCandidate,
    settings: Settings,
    configuration: EmbeddingConfiguration,
) -> list[ArticleChunk]:
    """Build chunks from the sanitized HTML supplied by the chunking pass."""
    passages: list[Document] = extract_passages(cleaned_html)
    if not passages:
        raise ValueError("Indexable article produced no readable passages")
    for passage in passages:
        get_metadata(passage).update(
            {
                "source_type": SourceType.ARTICLE.value,
                "source_id": candidate.snapshot.article_id,
                "upstream_id": candidate.upstream_id,
            }
        )
    pr(
        {
            "status": "success",
            "article_id": candidate.snapshot.article_id,
            "upstream_id": candidate.upstream_id,
            "passage_count": len(passages),
        },
        "ArticleIndex.chunk_prepared_article.extract_passages",
    )
    chunks = chunk_article(
        passages=passages,
        article_title=candidate.snapshot.title,
        settings=settings,
        configuration=configuration,
    )
    if not chunks:
        raise ValueError("Indexable article produced no chunks")
    pr(
        {
            "status": "success",
            "article_id": candidate.snapshot.article_id,
            "upstream_id": candidate.upstream_id,
            "passage_count": len(passages),
            "chunk_count": len(chunks),
        },
        "ArticleIndex.chunk_prepared_article.chunk_article",
    )
    return chunks
