"""Commit a validated page, its observations and the next checkpoint together."""

from time import perf_counter

from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobItem, IngestionPhase
from src.ingestion.repositories.jobs import get_ingestion_job
from src.ingestion.schemas.ioqs import IOQSPage, IOQSRecord
from src.ingestion.schemas.resources import InventorySnapshot
from src.ingestion.services.job_lifecycle import is_phase_active
from src.ingestion.services.resources import ScanOperations, ordered_inputs


class MirrorWriteError(Exception):
    """Carry only the failed observation across a page rollback."""

    def __init__(self, upstream_id: int, title: str, source_id: int | None):
        super().__init__(f"Could not mirror upstream record {upstream_id}")
        self.upstream_id = upstream_id
        self.title = title
        self.source_id = source_id


async def mirror_page[
    Record: IOQSRecord, Metadata, Snapshot: InventorySnapshot
](
    session_factory: SessionFactory,
    *,
    job_id: int,
    operations: ScanOperations[Record, Metadata, Snapshot],
    page: IOQSPage[Record],
    inventory: dict[int, Snapshot],
) -> None:
    started_at = perf_counter()
    async with session_factory.begin() as session:
        job = await get_ingestion_job(session, job_id, operations.source_type)

        # Job 42 already committed page 1 and now expects page 2.
        # Replaying page 1 must leave the original observation untouched.
        if page.current_page < job.next_page:
            return

        # A delayed page 2 cannot modify job 42 after synchronization
        # has finished and job.phase has advanced to PREPARE.
        if (
            not is_phase_active(job, IngestionPhase.SYNCHRONIZE)
            or page.current_page != job.next_page
        ):
            raise ValueError("Unexpected page or inactive scan")
        if page.per_page != job.page_size or job.expected_total not in (
            None,
            page.total,
        ):
            raise ValueError("Inventory bounds changed")
        job.expected_total = page.total
        await session.flush()

        for incoming in ordered_inputs(operations.handler, page.data):
            # A handler for another resource must never write job 42's observations.
            if incoming.source_type != operations.source_type:
                raise ValueError("Resource does not match scan")
            snapshot = inventory.get(incoming.upstream_id)
            try:
                source_id, action = await operations.mirror(session, incoming, snapshot)
                # Upstream 817 may have local source_id=23. Save both.
                session.add(
                    IngestionJobItem(
                        job_id=job_id,
                        source_type=incoming.source_type,
                        upstream_id=incoming.upstream_id,
                        source_id=source_id,
                        title=incoming.title,
                        action=action,
                    )
                )
                # Attribute immediate constraint failures to this observation.
                await session.flush()
            except Exception as exc:
                raise MirrorWriteError(
                    incoming.upstream_id,
                    incoming.title,
                    snapshot.source_id if snapshot else None,
                ) from exc

        job.next_page += 1

    pr(
        {
            "status": "success",
            "job_id": job_id,
            "page": page.current_page,
            "source_type": operations.source_type.value,
            "committed_records": len(page.data),
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        "Ingestion.mirror_page",
    )
