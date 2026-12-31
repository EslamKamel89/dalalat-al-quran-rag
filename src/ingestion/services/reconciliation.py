"""Finalize resource inventory coverage or record a synchronization failure."""

from datetime import UTC, datetime

from sqlalchemy.exc import DBAPIError

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.job_items import observed_upstream_ids
from src.ingestion.repositories.jobs import get_ingestion_job, lock_inventory
from src.ingestion.schemas.ioqs import IOQSRecord
from src.ingestion.schemas.resources import InventorySnapshot
from src.ingestion.services.mirroring import MirrorWriteError
from src.ingestion.services.resources import ScanOperations
from src.ingestion.services.job_lifecycle import check_cancellation, is_phase_active


async def complete_synchronization[
    Record: IOQSRecord, Metadata, Snapshot: InventorySnapshot
](
    session_factory: SessionFactory,
    job_id: int,
    inventory: dict[int, Snapshot],
    operations: ScanOperations[Record, Metadata, Snapshot],
) -> None:
    """Finalize inventory and complete or advance the job atomically."""
    source_type = operations.source_type
    async with session_factory.begin() as session:
        await lock_inventory(session, source_type)
        job = await get_ingestion_job(session, job_id, source_type)

        # Job 42 must still be synchronizing and have committed
        # at least one page before automatic deletion is authorized.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE) or job.next_page == 1:
            raise RuntimeError("No active scan with committed pages")
        # Job 42 keeps its committed pages. Do not delete missing records
        # or advance to PREPARE after an operator requested cancellation.
        check_cancellation(job)
        observed = await observed_upstream_ids(session, job_id, source_type)
        if not observed:
            raise RuntimeError("Cannot finalize an empty resource inventory")
        if len(observed) != job.expected_total:
            raise RuntimeError("Incomplete committed resource inventory")

        for upstream_id in sorted(inventory.keys() - observed):
            snapshot = inventory[upstream_id]
            await operations.remove_missing(session, upstream_id, snapshot)
            session.add(
                IngestionJobItem(
                    job_id=job_id,
                    source_type=source_type,
                    upstream_id=upstream_id,
                    source_id=snapshot.source_id,
                    title=snapshot.title,
                    is_missing=True,
                    snapshot_ingested_at=snapshot.last_ingestion_time,
                    snapshot_deleted_at=snapshot.deleted_at,
                )
            )

        # The complete inventory and all missing-record deletions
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


async def fail_synchronization(
    session_factory: SessionFactory,
    job_id: int,
    failed: MirrorWriteError | None,
    source_type: SourceType,
) -> None:
    async with session_factory.begin() as session:
        await lock_inventory(session, source_type)
        job = await get_ingestion_job(session, job_id, source_type)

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
                        source_type=source_type,
                        upstream_id=failed.upstream_id,
                        source_id=failed.source_id,
                        title=failed.title,
                        # Job 42 could not mirror upstream record 17.
                        # The page rolled back, so action remains None
                        # and failed_phase records where the write failed.
                        failed=True,
                        failed_phase=IngestionPhase.SYNCHRONIZE,
                    )
                )
        except DBAPIError as exc:
            pr(
                {"job_id": job_id, "error_type": type(exc).__name__},
                "Ingestion.failure_item.unavailable",
            )
