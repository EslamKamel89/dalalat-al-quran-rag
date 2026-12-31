"""Run standalone article scans or synchronize an already admitted job."""

from time import perf_counter

import httpx

from src.articles.clients.ioqs import IOQSArticleClient
from src.articles.models.storage import SourceType
from src.articles.repositories.articles import ArticleSnapshot, get_article_inventory
from src.articles.schemas.ioqs import IOQSArticle
from src.articles.services.handler import ArticleHandler, ArticleMetadata
from src.articles.services.mirroring import mirror_article
from src.articles.services.reconciliation import remove_missing_article
from src.articles.services.scan_reports import (
    ArticleScanResult,
    get_article_scan_result,
)
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.services.job_lifecycle import (
    IngestionCancelled,
    cancel_ingestion_job,
)
from src.ingestion.services.jobs import start_ingestion_job
from src.ingestion.services.resources import ScanOperations
from src.ingestion.services.synchronization import synchronize_resource


def article_scan_operations() -> (
    ScanOperations[IOQSArticle, ArticleMetadata, ArticleSnapshot]
):
    return ScanOperations(
        source_type=SourceType.ARTICLE,
        handler=ArticleHandler(),
        load_inventory=get_article_inventory,
        mirror=mirror_article,
        remove_missing=remove_missing_article,
    )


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
    started_at = perf_counter()
    # Job 42 uses the same article operations for standalone and worker scans.
    result = await synchronize_resource(
        session_factory,
        job_id=job_id,
        page_size=client.page_size,
        pages=client.iter_pages(),
        operations=article_scan_operations(),
        read_report=get_article_scan_result,
    )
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
        "ArticleMirror.synchronize_articles",
    )
    return result
