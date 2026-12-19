from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionPhase,
)


async def lock_article_inventory(session: AsyncSession) -> None:
    # PostgreSQL's two-key namespace is separate from the bigint article locks.
    await session.exec(select(func.pg_advisory_xact_lock(51001, 1)))


async def require_idle_inventory(session: AsyncSession) -> None:
    await lock_article_inventory(session)
    running = select(IngestionJob).where(
        col(IngestionJob.source_type) == SourceType.ARTICLE,
        col(IngestionJob.status) == IngestionJobStatus.RUNNING,
    )
    if (await session.exec(running)).first() is not None:
        raise RuntimeError("An article scan is running or requires recovery")


async def get_article_job(session: AsyncSession, job_id: int) -> IngestionJob:
    statement = (
        select(IngestionJob)
        .where(
            col(IngestionJob.id) == job_id,
            col(IngestionJob.source_type) == SourceType.ARTICLE,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    job = (await session.exec(statement)).one_or_none()
    if job is None:
        raise ValueError("Unknown article scan")
    return job


async def get_article_items(
    session: AsyncSession, job_id: int
) -> list[IngestionJobItem]:
    statement = (
        select(IngestionJobItem)
        .where(
            col(IngestionJobItem.job_id) == job_id,
            col(IngestionJobItem.source_type) == SourceType.ARTICLE,
        )
        .order_by(col(IngestionJobItem.upstream_id))
    )
    return list((await session.exec(statement)).all())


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

    # Synchronization failures are recorded by _fail_article_synchronization().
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
