"""Read a bounded page of historical items and verify current article links."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import and_, func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from src.articles.models.storage import Article, SourceType
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionPhase
from src.ingestion.repositories.dashboard import PAGE_SIZE, page_bounds, page_numbers


@dataclass(frozen=True, slots=True)
class ItemFilters:
    kind: Literal["all", "failed", "missing", "local_only"] = "all"
    failed_phase: IngestionPhase | None = None
    upstream_id: int | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class JobItemPage:
    rows: Sequence[tuple[IngestionJobItem, int | None]] = ()
    total: int = 0
    page: int = 1
    pages: int = 0
    first: int = 0
    last: int = 0
    numbers: range = range(0)


async def read_job_items(
    session: AsyncSession,
    job: IngestionJob,
    filters: ItemFilters,
    page: int,
) -> JobItemPage:
    if filters.error:
        return JobItemPage()

    item = IngestionJobItem
    criteria = [col(item.job_id) == job.id, col(item.source_type) == job.source_type]
    if filters.kind == "missing":
        criteria.append(col(item.is_missing).is_(True))
    elif filters.kind == "local_only":
        criteria.append(col(item.local_only).is_(True))
    # Local-only item #701 can also have a recorded Embed failure.
    if filters.kind == "failed" or filters.failed_phase is not None:
        criteria.append(col(item.failed).is_(True))
    if filters.failed_phase is not None:
        criteria.append(col(item.failed_phase) == filters.failed_phase)
    if filters.upstream_id is not None:
        criteria.append(col(item.upstream_id) == filters.upstream_id)

    count = select(func.count()).select_from(item).where(*criteria)
    total = (await session.exec(count)).one()
    page, pages = page_bounds(page, total)
    offset = (page - 1) * PAGE_SIZE

    # The saved row survives deletion. If upstream #701 moved from local
    # #17 to #38, the outer join keeps #17 visible without linking to #38.
    query = (
        Select[IngestionJobItem, int | None](item, col(Article.id))
        .outerjoin(
            Article,
            and_(
                col(item.source_type) == SourceType.ARTICLE,
                col(item.source_id) == Article.id,
                col(item.upstream_id) == Article.upstream_id,
            ),
        )
        .where(*criteria)
        .order_by(col(item.upstream_id))
        .offset(offset)
        .limit(PAGE_SIZE)
    )
    rows = (await session.exec(query)).all()
    return JobItemPage(
        rows=rows,
        total=total,
        page=page,
        pages=pages,
        first=offset + 1 if total else 0,
        last=offset + len(rows),
        numbers=page_numbers(page, pages),
    )
