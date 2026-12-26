"""Run standalone article scans or synchronize an already admitted job."""

from asyncio import CancelledError
from time import perf_counter

import httpx

from src.articles.clients.ioqs import IOQSArticleClient
from src.articles.repositories.articles import ArticleSnapshot, get_article_inventory
from src.articles.services.mirroring import ArticleWriteError, mirror_page
from src.articles.services.reconciliation import (
    complete_article_synchronization,
    fail_article_synchronization,
)
from src.articles.services.scan_reports import (
    ArticleScanResult,
    get_article_scan_result,
)
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.repositories.jobs import get_article_job
from src.ingestion.services.job_lifecycle import (
    IngestionCancelled,
    cancel_ingestion_job,
    check_phase_entry,
    fail_ingestion_job,
    is_phase_active,
)
from src.ingestion.services.jobs import start_ingestion_job


async def run_article_scan(
    session_factory: SessionFactory,
    settings: Settings,
    *,
    job_id: int | None = None,
) -> ArticleScanResult:
    async with httpx.AsyncClient() as http_client:
        client = IOQSArticleClient(client=http_client, settings=settings)
        return await scan_articles(session_factory, client, job_id=job_id)


async def scan_articles(
    session_factory: SessionFactory,
    client: IOQSArticleClient,
    *,
    job_id: int | None = None,
) -> ArticleScanResult:
    """Start a standalone synchronization or read a saved report."""
    # job_id=41 replays its saved report without another IOQS request.
    if job_id is not None:
        return await get_article_scan_result(session_factory, job_id)

    job_id = await start_article_scan(session_factory, client.page_size)
    try:
        return await synchronize_articles(session_factory, client, job_id=job_id)
    except IngestionCancelled:
        # A standalone scan has no coordinator. Return its committed report.
        await cancel_ingestion_job(
            session_factory, job_id=job_id, phase=IngestionPhase.SYNCHRONIZE
        )
        return await get_article_scan_result(session_factory, job_id)


async def start_article_scan(
    session_factory: SessionFactory,
    page_size: int,
) -> int:
    """Start a standalone synchronization job."""

    # scan_articles() without a job_id starts a new standalone scan.
    # Job 41 synchronizes IOQS articles and stops after inventory completion.
    return await start_ingestion_job(
        session_factory,
        mode=IngestionMode.SYNC_ONLY,
        initial_phase=IngestionPhase.SYNCHRONIZE,
        page_size=page_size,
    )


async def synchronize_articles(
    session_factory: SessionFactory,
    client: IOQSArticleClient,
    *,
    job_id: int,
) -> ArticleScanResult:
    """Synchronize a fresh running job using its existing durable identity."""
    title = "ArticleMirror.synchronize_articles"
    started_at = perf_counter()

    # Reject invalid invocations without failing another phase or a partial scan.
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)
        # FULL job 42 can start here. EMBED_ONLY job 43 never contacts IOQS.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE):
            raise RuntimeError("Job is not eligible for synchronization")
        if job.page_size != client.page_size:
            raise ValueError("IOQS page size does not match the ingestion job")
        # next_page=2 means page 1 already committed. A fresh job must start at page 1.
        if job.next_page != 1 or job.expected_total is not None:
            raise RuntimeError("Synchronization has already started")

    try:
        pr({"status": "started", "job_id": job_id}, title)
        async with session_factory() as session:
            inventory: dict[int, ArticleSnapshot] = await get_article_inventory(session)
        # Job 42 may have been cancelled while loading inventory. Check before
        # iter_pages() sends the first request, including for standalone scans.
        await check_phase_entry(
            session_factory, job_id=job_id, phase=IngestionPhase.SYNCHRONIZE
        )
        async for page in client.iter_pages():
            await mirror_page(
                session_factory,
                job_id=job_id,
                page=page,
                inventory=inventory,
            )
            # If cancellation arrived during page 1 of 3, mirror_page() has
            # committed next_page=2 and its snapshots. Stop before fetching page 2.
            # The final page goes through the locked reconciliation check below.
            if page.current_page < page.last_page:
                await check_phase_entry(
                    session_factory, job_id=job_id, phase=IngestionPhase.SYNCHRONIZE
                )
        # Job 42 advances to PREPARE with the same job_id and committed inventory.
        await complete_article_synchronization(session_factory, job_id, inventory)
    except IngestionCancelled:
        raise
    except (Exception, CancelledError) as exc:
        failed = exc.item if isinstance(exc, ArticleWriteError) else None
        pr(
            {"status": "failed", "job_id": job_id, "error_type": type(exc).__name__},
            title,
        )
        await fail_article_synchronization(session_factory, job_id, failed)
        if isinstance(exc, ArticleWriteError) and exc.__cause__ is not None:
            raise exc.__cause__ from None
        raise

    try:
        result = await get_article_scan_result(session_factory, job_id)
    except (Exception, CancelledError):
        # Only this invocation's successful handoff can own the PREPARE failure.
        await fail_ingestion_job(
            session_factory, job_id=job_id, phase=IngestionPhase.PREPARE
        )
        raise
    pr(
        {
            "status": result.status.value,
            "job_id": job_id,
            "pages": result.pages,
            "observed": result.observed,
            "missing": result.missing_count,
            "failed": result.failed,
            "actions": {
                action.value: len(items) for action, items in result.by_action().items()
            },
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )
    return result
