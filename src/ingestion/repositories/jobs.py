from sqlalchemy import func, update
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionPhase,
)


class ArticleIngestionBusyError(RuntimeError):
    """An article ingestion job is already queued or running."""


async def lock_article_inventory(session: AsyncSession) -> None:
    # PostgreSQL's two-key namespace is separate from the bigint article locks.
    await session.exec(select(func.pg_advisory_xact_lock(51001, 1)))


async def require_idle_inventory(session: AsyncSession) -> None:
    """Reject admission while an article job is queued or running."""

    # 1. Concurrent requests A and B compete for the same inventory lock.
    # B waits until A commits or rolls back its admission transaction.
    await lock_article_inventory(session)

    # 2. Request A committed job 42 as QUEUED.
    # Request B must reject admission even before a worker starts job 42.
    active_job = (
        select(IngestionJob.id)
        .where(
            col(IngestionJob.source_type) == SourceType.ARTICLE,
            col(IngestionJob.status).in_(
                (
                    IngestionJobStatus.QUEUED,
                    IngestionJobStatus.RUNNING,
                )
            ),
        )
        .limit(1)
    )

    # 3. Job 42 blocks admission until it reaches COMPLETED or FAILED.
    if (await session.exec(active_job)).first() is not None:
        raise ArticleIngestionBusyError("An article ingestion job is queued or running")


async def claim_ingestion_job(
    session: AsyncSession,
    *,
    job_id: int,
    source_type: SourceType,
) -> IngestionJob | None:
    """Claim an unstarted job. The caller must commit before executing it."""
    # For job_id=42, source_type=ARTICLE cannot claim a tag job with that ID.
    statement = (
        update(IngestionJob)
        .where(
            col(IngestionJob.id) == job_id,
            col(IngestionJob.source_type) == source_type,
            col(IngestionJob.status) == IngestionJobStatus.QUEUED,
            col(IngestionJob.attempts) == 0,
            col(IngestionJob.started_at).is_(None),
            col(IngestionJob.finished_at).is_(None),
            col(IngestionJob.cancellation_requested_at).is_(None),
            col(IngestionJob.cancelled_at).is_(None),
        )
        .values(
            status=IngestionJobStatus.RUNNING,
            started_at=func.now(),
            attempts=1,
        )
        .returning(IngestionJob)
        .execution_options(populate_existing=True)
    )
    # Once job 42 commits as RUNNING, a second delivery matches no row.
    result = await session.exec(statement)
    return result.scalar_one_or_none()


async def lock_article_job(
    session: AsyncSession,
    job_id: int,
) -> IngestionJob | None:
    """Lock the requested article job and refresh its committed state."""

    # Operator A and operator B both request job 42.
    # The second transaction waits for the first transaction to finish.
    statement = (
        select(IngestionJob)
        .where(
            col(IngestionJob.id) == job_id,
            col(IngestionJob.source_type) == SourceType.ARTICLE,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    # A missing job or a tag job returns None.
    # Never substitute another article job.
    return (await session.exec(statement)).one_or_none()


async def get_article_job(
    session: AsyncSession,
    job_id: int,
) -> IngestionJob:
    """Require an existing locked article ingestion job."""

    # Existing processing operations require job 42 to exist.
    job = await lock_article_job(session, job_id)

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
