from time import perf_counter

from bs4.exceptions import ParserRejectedMarkup
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import Article, ArticleIndexingStatus, SourceType
from src.articles.repositories.articles import (
    get_article_by_upstream_id,
    get_article_for_update,
    lock_article_identity,
)
from src.articles.repositories.indexing import (
    IndexingCandidate,
    get_indexing_candidates,
)
from src.articles.services.cleaning import clean_article_html
from src.ingestion.services.cleaning import CleanedHTML
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    validate_article_snapshot,
)
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.ingestion.repositories.jobs import get_ingestion_job
from src.ingestion.services.job_lifecycle import check_phase_entry, is_phase_active


async def prepare_articles(
    session_factory: SessionFactory,
    *,
    job_id: int,
    settings: Settings,
) -> None:
    """Prepare all eligible articles during the PREPARE phase."""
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
            # If job 42 is cancelled while cleaning article 17, commit its
            # outcome first. Stop here before starting 18 in the same batch.
            await check_phase_entry(
                session_factory, job_id=job_id, phase=IngestionPhase.PREPARE
            )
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
    job = await get_ingestion_job(session, job_id)
    if not is_phase_active(job, IngestionPhase.PREPARE):
        raise RuntimeError("Job is no longer eligible for preparation")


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
    article = await load_article_for_indexing(session_factory, candidate)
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


async def load_article_for_indexing(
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
    cleaned: CleanedHTML,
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
    cleaned: CleanedHTML | None,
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
