"""Read resource report rows and record processing failures on saved items."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionPhase
from src.ingestion.repositories.jobs import get_ingestion_job


async def observed_upstream_ids(
    session: AsyncSession, job_id: int, source_type: SourceType
) -> set[int]:
    # A failed write for upstream_id=817 has no action. It cannot count
    # toward the coverage that authorizes missing-record deletion.
    item = IngestionJobItem
    statement = select(col(item.upstream_id)).where(
        col(item.job_id) == job_id,
        col(item.source_type) == source_type,
        col(item.action).is_not(None),
    )
    return set(await session.exec(statement))


async def set_processing_item_failure(
    session: AsyncSession,
    *,
    job_id: int,
    source_type: SourceType,
    upstream_id: int,
    phase: IngestionPhase,
    failed: bool,
    expected_source_id: int,
) -> None:
    """Record or clear a processing failure on an existing job item."""

    # Synchronization failures are recorded by fail_synchronization().
    # This helper updates existing preparation, chunking or embedding items.
    if phase not in (
        IngestionPhase.PREPARE,
        IngestionPhase.CHUNK,
        IngestionPhase.EMBED,
    ):
        raise ValueError("Expected a local processing phase")
    # Job 42 and job 43 can both contain upstream_id=817.
    # Lock only the item belonging to the requested job and resource.
    item = await session.get(
        IngestionJobItem,
        (job_id, source_type, upstream_id),
        with_for_update=True,
        populate_existing=True,
    )
    if item is None or item.is_missing or item.source_id is None:
        raise ValueError("Expected an existing processing job item")
    # Job 42 observed upstream_id=817 as source_id=17.
    # A replacement article with source_id=29 must not update that item.
    if item.source_id != expected_source_id:
        raise ValueError("Ingestion item source identity mismatch")
    # Job 43 cannot turn an incompatible build into a successful retry
    # under its original pin. A compatible run gets a separate job ID.
    if item.incompatible_generation_id is not None:
        raise ValueError("Incompatible generation requires a separate job")
    if item.local_only:
        # Job 43 embeds source_id=17 from stored chunks.
        # No IOQS action exists, and only EMBED may update this item.
        if phase != IngestionPhase.EMBED or item.action is not None:
            raise ValueError("Invalid local-only embedding outcome")
    elif item.action is None:
        # A failed synchronization observation has no committed action.
        # It cannot become a preparation, chunking or embedding result.
        raise ValueError("Expected a committed mirror action")
    # A PREPARE retry must not erase an unresolved CHUNK failure
    # belonging to the same job item.
    if item.failed_phase is not None and item.failed_phase != phase:
        raise ValueError("Processing failure phase mismatch")

    # Job 43's embedding attempt fails:
    # failed=True → item.failed=True, item.failed_phase=EMBED.
    # Its successful EMBED retry clears both values together.
    item.failed = failed
    item.failed_phase = phase if failed else None


@dataclass(frozen=True, slots=True)
class ScanHistory:
    job: IngestionJob
    observations: list[IngestionJobItem]
    missing: list[IngestionJobItem]
    local: list[IngestionJobItem]


async def read_scan_history(
    session: AsyncSession, job_id: int, source_type: SourceType
) -> ScanHistory:
    # Job 42's page count and observations come from one locked job.
    # Never consult current source rows to reconstruct historical titles.
    job = await get_ingestion_job(session, job_id, source_type)
    statement = (
        select(IngestionJobItem)
        .where(
            col(IngestionJobItem.job_id) == job_id,
            col(IngestionJobItem.source_type) == source_type,
        )
        .order_by(col(IngestionJobItem.upstream_id))
    )
    rows = (await session.exec(statement)).all()
    return ScanHistory(
        job=job,
        observations=[row for row in rows if not row.is_missing and not row.local_only],
        missing=[row for row in rows if row.is_missing],
        local=[row for row in rows if row.local_only],
    )


async def read_source_history(
    session: AsyncSession,
    *,
    source_type: SourceType,
    source_id: int,
    upstream_id: int,
    offset: int,
    limit: int,
) -> Sequence[tuple[IngestionJob, IngestionJobItem]]:
    # A tag and article can both have local ID 23 and upstream ID 817.
    # Both sides of the join must match the requested resource.
    job, item = IngestionJob, IngestionJobItem
    query = (
        select(job, item)
        .join(item, col(item.job_id) == job.id)
        .where(
            col(job.source_type) == source_type,
            col(item.source_type) == source_type,
            col(item.source_id) == source_id,
            col(item.upstream_id) == upstream_id,
        )
        .order_by(col(job.created_at).desc(), col(job.id).desc())
        .offset(offset)
        .limit(limit)
    )
    return (await session.exec(query)).all()
