from sqlalchemy import func, update
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobStatus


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
    if await active_article_job_id(session) is not None:
        raise ArticleIngestionBusyError("An article ingestion job is queued or running")


async def active_article_job_id(session: AsyncSession) -> int | None:
    """Read the blocker without acquiring the admission lock on dashboard visits."""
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
