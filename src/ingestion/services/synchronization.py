"""Drive an admitted scan from the first page to its committed report."""

from asyncio import CancelledError
from collections.abc import AsyncIterator, Awaitable, Callable

from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.repositories.jobs import get_ingestion_job
from src.ingestion.schemas.ioqs import IOQSPage, IOQSRecord
from src.ingestion.schemas.resources import InventorySnapshot
from src.ingestion.services.job_lifecycle import (
    IngestionCancelled,
    check_phase_entry,
    fail_ingestion_job,
    is_phase_active,
)
from src.ingestion.services.mirroring import MirrorWriteError, mirror_page
from src.ingestion.services.reconciliation import (
    complete_synchronization,
    fail_synchronization,
)
from src.ingestion.services.resources import ScanOperations


async def synchronize_resource[
    Record: IOQSRecord, Metadata, Snapshot: InventorySnapshot, Report
](
    session_factory: SessionFactory,
    *,
    job_id: int,
    page_size: int,
    pages: AsyncIterator[IOQSPage[Record]],
    operations: ScanOperations[Record, Metadata, Snapshot],
    read_report: Callable[[SessionFactory, int], Awaitable[Report]],
) -> Report:
    source_type = operations.source_type
    title = f"Ingestion.synchronize.{source_type.value}"

    # Reject invalid invocations without failing another phase or a partial scan.
    async with session_factory.begin() as session:
        job = await get_ingestion_job(session, job_id, source_type)
        # FULL job 42 can start here. EMBED_ONLY job 43 never contacts IOQS.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE):
            raise RuntimeError("Job is not eligible for synchronization")
        if job.page_size != page_size:
            raise ValueError("IOQS page size does not match the ingestion job")
        # next_page=2 means page 1 already committed. A fresh job must start at page 1.
        if job.next_page != 1 or job.expected_total is not None:
            raise RuntimeError("Synchronization has already started")

    try:
        pr({"status": "started", "job_id": job_id}, title)
        async with session_factory() as session:
            inventory = await operations.load_inventory(session)
        # Job 42 may have been cancelled while loading inventory. Check before
        # iter_pages() sends the first request, including for standalone scans.
        await check_phase_entry(
            session_factory,
            job_id=job_id,
            phase=IngestionPhase.SYNCHRONIZE,
            source_type=source_type,
        )
        async for page in pages:
            await mirror_page(
                session_factory,
                job_id=job_id,
                page=page,
                operations=operations,
                inventory=inventory,
            )
            # If cancellation arrived during page 1 of 3, mirror_page() has
            # committed next_page=2 and its snapshots. Stop before fetching page 2.
            # The final page goes through the locked reconciliation check below.
            if page.current_page < page.last_page:
                await check_phase_entry(
                    session_factory,
                    job_id=job_id,
                    phase=IngestionPhase.SYNCHRONIZE,
                    source_type=source_type,
                )
        # Job 42 advances to PREPARE with the same job_id and committed inventory.
        await complete_synchronization(session_factory, job_id, inventory, operations)
    except IngestionCancelled:
        raise
    except (Exception, CancelledError) as exc:
        failed = exc if isinstance(exc, MirrorWriteError) else None
        pr(
            {"status": "failed", "job_id": job_id, "error_type": type(exc).__name__},
            title,
        )
        await fail_synchronization(session_factory, job_id, failed, source_type)
        if failed is not None and failed.__cause__ is not None:
            raise failed.__cause__ from None
        raise

    try:
        return await read_report(session_factory, job_id)
    except (Exception, CancelledError):
        # Only this invocation's successful handoff can own the PREPARE failure.
        await fail_ingestion_job(
            session_factory,
            job_id=job_id,
            phase=IngestionPhase.PREPARE,
            source_type=source_type,
        )
        raise
