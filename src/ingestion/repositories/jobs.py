from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionJobStatus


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


async def set_job_item_failure(
    session: AsyncSession,
    *,
    job_id: int,
    source_type: SourceType,
    upstream_id: int,
    failed: bool,
) -> None:
    """Update an indexing outcome without replacing the original observation."""
    item = await session.get(
        IngestionJobItem,
        (job_id, source_type, upstream_id),
        with_for_update=True,
        populate_existing=True,
    )
    if item is None or item.is_missing or item.action is None:
        raise ValueError("Expected a committed mirror action")
    item.failed = failed
