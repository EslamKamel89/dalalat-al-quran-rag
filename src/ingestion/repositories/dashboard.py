"""Read the active article job and a bounded page of committed job history."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionJobStatus

PAGE_SIZE = 20


@dataclass
class JobSummary:
    job: IngestionJob
    failed_items: int
    elapsed: timedelta | None


@dataclass
class JobPage:
    page: int
    pages: int
    total: int
    refreshed_at: datetime
    active: JobSummary | None
    rows: list[JobSummary]


async def read_job_page(session: AsyncSession, page: int) -> JobPage:
    total = (await session.exec(select(func.count()).select_from(IngestionJob))).one()
    # With 21 jobs, page 3 becomes page 2. Empty history still opens at page 1.
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(1, min(page, pages))

    # Job 42 can complete with two failed article items. A foreign item or a
    # job-level failure alone must not increase failed_items.
    failed_items = (
        select(func.count())
        .select_from(IngestionJobItem)
        .where(
            col(IngestionJobItem.job_id) == IngestionJob.id,
            col(IngestionJobItem.source_type) == IngestionJob.source_type,
            col(IngestionJobItem.failed).is_(True),
        )
        .correlate(IngestionJob)
        .scalar_subquery()
    )
    ordered = select(IngestionJob, failed_items).order_by(
        col(IngestionJob.created_at).desc(), col(IngestionJob.id).desc()
    )
    # Exclusive admission allows at most one active article job, even when
    # the user is viewing older history. Its status cannot prove worker health.
    active_query = ordered.where(
        col(IngestionJob.source_type) == SourceType.ARTICLE,
        col(IngestionJob.status).in_((IngestionJobStatus.QUEUED, IngestionJobStatus.RUNNING)),
    ).limit(1)
    active = (await session.exec(active_query)).first()
    history = (await session.exec(ordered.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE))).all()
    refreshed_at = datetime.now(UTC)

    def summarize(job: IngestionJob, failures: int) -> JobSummary:
        # Started 09:14:07, refreshed 09:22:30 → 8m 23s. A queued job has no
        # elapsed execution time. Never extend a terminal job with a missing end.
        end = refreshed_at if job.status == IngestionJobStatus.RUNNING else job.finished_at
        elapsed = None
        if job.started_at is not None and end is not None and end >= job.started_at:
            elapsed = end - job.started_at
        return JobSummary(job, failures, elapsed)

    return JobPage(
        page, pages, total, refreshed_at,
        summarize(*active) if active is not None else None,
        [summarize(*row) for row in history],
    )
