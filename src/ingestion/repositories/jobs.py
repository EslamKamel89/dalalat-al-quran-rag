from sqlalchemy import func, update
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobStatus


INVENTORY_LOCK_KEYS = {
    SourceType.ARTICLE: 1,
    SourceType.TAG: 2,
    SourceType.VERSE_EXPLANATION: 3,
}


class IngestionBusyError(RuntimeError):
    """An ingestion job for this resource is already queued or running."""


async def lock_inventory(
    session: AsyncSession, source_type: SourceType = SourceType.ARTICLE
) -> None:
    # PostgreSQL's two-key namespace is separate from the bigint article locks.
    # Keep the deployed article key (51001, 1). Tag admission can proceed
    # while an article reset holds its own transaction lock.
    key = INVENTORY_LOCK_KEYS[source_type]
    await session.exec(select(func.pg_advisory_xact_lock(51001, key)))


async def require_idle_inventory(
    session: AsyncSession, source_type: SourceType = SourceType.ARTICLE
) -> None:
    """Reject admission while a job for this resource is queued or running."""

    # 1. Concurrent requests A and B compete for the same inventory lock.
    # B waits until A commits or rolls back its admission transaction.
    await lock_inventory(session, source_type)

    # 2. Request A committed job 42 as QUEUED.
    # Request B must reject admission even before a worker starts job 42.
    if await active_job_id(session, source_type) is not None:
        raise IngestionBusyError(
            f"An ingestion job for {source_type.value} is queued or running"
        )


async def active_job_id(
    session: AsyncSession, source_type: SourceType = SourceType.ARTICLE
) -> int | None:
    """Read the blocker without acquiring the admission lock on dashboard visits."""
    active_job = (
        select(IngestionJob.id)
        .where(
            col(IngestionJob.source_type) == source_type,
            col(IngestionJob.status).in_(
                (
                    IngestionJobStatus.QUEUED,
                    IngestionJobStatus.RUNNING,
                )
            ),
        )
        .limit(1)
    )

    return (await session.exec(active_job)).first()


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


async def lock_ingestion_job(
    session: AsyncSession,
    job_id: int,
    source_type: SourceType = SourceType.ARTICLE,
) -> IngestionJob | None:
    """Lock the requested resource job and refresh its committed state."""

    # Operator A and operator B both request job 42.
    # The second transaction waits for the first transaction to finish.
    statement = (
        select(IngestionJob)
        .where(
            col(IngestionJob.id) == job_id,
            col(IngestionJob.source_type) == source_type,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    # A mismatched resource returns None even when the job ID exists.
    return (await session.exec(statement)).one_or_none()


async def get_ingestion_job(
    session: AsyncSession,
    job_id: int,
    source_type: SourceType = SourceType.ARTICLE,
) -> IngestionJob:
    """Require an existing locked ingestion job."""

    # Existing processing operations require job 42 to exist.
    job = await lock_ingestion_job(session, job_id, source_type)

    if job is None:
        raise ValueError(f"Unknown {source_type.value} scan")

    return job
