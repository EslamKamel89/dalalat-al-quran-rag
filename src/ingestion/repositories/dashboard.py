"""Read active article work and paginated job history."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionJobStatus

PAGE_SIZE = 20


@dataclass(frozen=True, slots=True)
class JobSummary:
    job: IngestionJob
    failed_items: int
    elapsed: timedelta | None


@dataclass(frozen=True, slots=True)
class JobPage:
    page: int
    pages: int
    total: int
    refreshed_at: datetime
    active: JobSummary | None
    rows: list[JobSummary]


def page_bounds(page: int, total: int) -> tuple[int, int]:
    # With 21 jobs or items, page 3 becomes page 2. Empty results open at page 1.
    pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    return max(1, min(page, pages)), pages


def page_numbers(page: int, pages: int) -> range:
    return range(max(1, page - 2), min(pages, page + 2) + 1)


async def read_job_page(session: AsyncSession, page: int) -> JobPage:
    total = (await session.exec(select(func.count()).select_from(IngestionJob))).one()
    page, pages = page_bounds(page, total)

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
        col(IngestionJob.status).in_(
            (IngestionJobStatus.QUEUED, IngestionJobStatus.RUNNING)
        ),
    ).limit(1)
    active = (await session.exec(active_query)).first()
    history = (
        await session.exec(ordered.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE))
    ).all()
    refreshed_at = datetime.now(UTC)

    def summarize(job: IngestionJob, failures: int) -> JobSummary:
        return JobSummary(job, failures, execution_duration(job, refreshed_at))

    return JobPage(
        page,
        pages,
        total,
        refreshed_at,
        summarize(*active) if active is not None else None,
        [summarize(*row) for row in history],
    )


def execution_duration(job: IngestionJob, refreshed_at: datetime) -> timedelta | None:
    # Started 09:14:07, refreshed 09:22:30 → 8m 23s. Never extend a terminal
    # job to the refresh time when its finish timestamp is missing.
    end = refreshed_at if job.status == IngestionJobStatus.RUNNING else job.finished_at
    if job.started_at is None or end is None or end < job.started_at:
        return None
    return end - job.started_at
