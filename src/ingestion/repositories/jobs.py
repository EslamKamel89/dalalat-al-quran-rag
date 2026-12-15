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


async def get_review_candidate(
    session: AsyncSession,
    job_id: int,
    upstream_id: int,
) -> IngestionJobItem:
    # Hold the publication lock until the caller commits the deletion.
    await require_idle_inventory(session)
    latest = (
        select(col(IngestionJob.id))
        .where(
            col(IngestionJob.source_type) == SourceType.ARTICLE,
            col(IngestionJob.status) == IngestionJobStatus.COMPLETED,
            col(IngestionJob.inventory_complete).is_(True),
        )
        .order_by(col(IngestionJob.id).desc())
        .limit(1)
    )
    if (await session.exec(latest)).first() != job_id:
        raise ValueError("Review requires the latest completed article inventory")

    # Starts are serialized, so even a later failed scan can invalidate absence.
    newer = (
        select(IngestionJobItem)
        .where(
            col(IngestionJobItem.job_id) > job_id,
            col(IngestionJobItem.source_type) == SourceType.ARTICLE,
            col(IngestionJobItem.upstream_id) == upstream_id,
            col(IngestionJobItem.is_missing).is_(False),
        )
        .limit(1)
    )
    if (await session.exec(newer)).first() is not None:
        raise ValueError("A newer scan observed this article")

    item = await session.get(
        IngestionJobItem,
        (job_id, SourceType.ARTICLE, upstream_id),
        with_for_update=True,
    )
    if item is None or not item.is_missing:
        raise ValueError("Article is not a deletion candidate")
    return item
