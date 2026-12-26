"""Finalize article inventory coverage or record a synchronization failure."""

from datetime import UTC, datetime

from sqlalchemy.exc import DBAPIError

from src.articles.models.storage import SourceType
from src.articles.repositories.articles import (
    ArticleSnapshot,
    get_article_for_update,
    lock_article_identity,
)
from src.articles.repositories.generations import retire_article_chunks
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    validate_article_snapshot,
)
from src.articles.services.scan_reports import ArticleScanItem
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.job_items import get_article_items
from src.ingestion.repositories.jobs import get_article_job, lock_article_inventory
from src.ingestion.services.job_lifecycle import check_cancellation, is_phase_active


async def complete_article_synchronization(
    session_factory: SessionFactory,
    job_id: int,
    inventory: dict[int, ArticleSnapshot],
) -> None:
    """Finalize inventory and complete or advance the job atomically."""
    async with session_factory.begin() as session:
        await lock_article_inventory(session)
        job: IngestionJob = await get_article_job(session, job_id)

        # Job 42 must still be synchronizing and have committed
        # at least one page before automatic deletion is authorized.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE) or job.next_page == 1:
            raise RuntimeError("No active scan with committed pages")
        # Job 42 keeps its committed pages. Do not delete missing articles
        # or advance to PREPARE after an operator requested cancellation.
        check_cancellation(job)
        rows: list[IngestionJobItem] = await get_article_items(session, job_id)
        observed: set[int] = {row.upstream_id for row in rows if row.action is not None}
        if not observed:
            raise RuntimeError("Cannot finalize an empty article inventory")
        if len(observed) != job.expected_total:
            raise RuntimeError("Incomplete committed article inventory")

        for upstream_id in sorted(inventory.keys() - observed):
            snapshot = inventory[upstream_id]
            await lock_article_identity(session, upstream_id)
            article = await get_article_for_update(session, upstream_id)
            if article is None:
                raise ArticleSnapshotConflict("Article disappeared during the scan")
            validate_article_snapshot(article, snapshot)
            await retire_article_chunks(session, article)
            await session.delete(article)

            session.add(
                IngestionJobItem(
                    job_id=job_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=upstream_id,
                    source_id=snapshot.article_id,
                    title=snapshot.title,
                    is_missing=True,
                    snapshot_ingested_at=snapshot.last_ingestion_time,
                    snapshot_deleted_at=snapshot.deleted_at,
                )
            )

        # The complete inventory and all missing-article deletions
        # commit together with the resulting job state.
        job.inventory_complete = True

        if job.mode == IngestionMode.SYNC_ONLY:
            # Job 41 requested synchronization only.
            # Its final phase remains SYNCHRONIZE.
            job.status = IngestionJobStatus.COMPLETED
            job.finished_at = datetime.now(UTC)
        else:
            # Job 42 requested FULL ingestion.
            # Its existing RUNNING status and null finished_at remain
            # unchanged while phase advances to PREPARE.
            job.phase = IngestionPhase.PREPARE


async def fail_article_synchronization(
    session_factory: SessionFactory,
    job_id: int,
    failed: ArticleScanItem | None,
) -> None:
    async with session_factory.begin() as session:
        await lock_article_inventory(session)
        job = await get_article_job(session, job_id)

        # A delayed synchronization failure must not fail job 42
        # after inventory completion moved it into PREPARE.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE):
            return
        job.status = IngestionJobStatus.FAILED
        job.finished_at = datetime.now(UTC)
        if failed is None:
            return
        # An unrepresentable upstream value must not roll back the job failure.
        try:
            async with session.begin_nested():
                session.add(
                    IngestionJobItem(
                        job_id=job_id,
                        source_type=SourceType.ARTICLE,
                        upstream_id=failed.upstream_id,
                        source_id=failed.article_id,
                        title=failed.title,
                        # Job 42 could not mirror upstream article 17.
                        # The page rolled back, so action remains None
                        # and failed_phase records where the write failed.
                        failed=True,
                        failed_phase=IngestionPhase.SYNCHRONIZE,
                    )
                )
        except DBAPIError as exc:
            pr(
                {"job_id": job_id, "error_type": type(exc).__name__},
                "ArticleMirror.failure_item.unavailable",
            )
