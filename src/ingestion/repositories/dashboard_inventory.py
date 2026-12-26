"""Aggregate historical job items into inventory coverage and failure counts."""

from dataclasses import dataclass

from sqlalchemy import func
from sqlmodel import col
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from src.articles.services.lifecycle import MirrorAction
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionMode,
    IngestionPhase,
)


@dataclass(frozen=True, slots=True)
class JobInventory:
    total: int
    actions: dict[MirrorAction, int]
    no_action: int
    missing: int
    local_only: int
    failed: int
    failures_by_phase: dict[IngestionPhase | None, int]
    observed: int
    remaining: int | None
    coverage: float | None


async def read_job_inventory(session: AsyncSession, job: IngestionJob) -> JobInventory:
    # Group by both fields so an Update that failed at Chunk contributes
    # to both totals, even when the operator filters the item list.
    item = IngestionJobItem
    query = (
        Select[MirrorAction | None, IngestionPhase | None, int, int, int, int](
            col(item.action),
            col(item.failed_phase),
            func.count(),
            func.count().filter(col(item.is_missing)),
            func.count().filter(col(item.local_only)),
            func.count().filter(col(item.failed)),
        )
        .where(col(item.job_id) == job.id, col(item.source_type) == job.source_type)
        .group_by(col(item.action), col(item.failed_phase))
    )
    actions = {action: 0 for action in MirrorAction}
    failures_by_phase: dict[IngestionPhase | None, int] = {}
    total = missing = local_only = 0
    for action, phase, count, absent, local, failures in await session.exec(query):
        if action is not None:
            actions[action] += count
        total += count
        missing += absent
        local_only += local
        if failures:
            failures_by_phase[phase] = failures_by_phase.get(phase, 0) + failures

    # Job 42 has 23 items including one missing article. All 22 upstream
    # observations count, even an identifiable failure with no mirror action.
    observed = total - missing - local_only
    expected = job.expected_total
    remaining: int | None = None
    coverage: float | None = None
    if (
        job.mode != IngestionMode.EMBED_ONLY
        and expected is not None
        and expected > 0
        and observed <= expected
        and (not job.inventory_complete or observed == expected)
    ):
        remaining = expected - observed
        coverage = 100 * observed / expected
    return JobInventory(
        total=total,
        actions=actions,
        no_action=total - sum(actions.values()),
        missing=missing,
        local_only=local_only,
        failed=sum(failures_by_phase.values()),
        failures_by_phase=failures_by_phase,
        observed=observed,
        remaining=remaining,
        coverage=coverage,
    )
