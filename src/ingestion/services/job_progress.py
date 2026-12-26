"""Describe committed job milestones without contacting a worker or broker."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus as Status,
    IngestionPhase,
)
from src.ingestion.repositories.dashboard import execution_duration
from src.ingestion.services.ingestion import resolve_phases

PhaseState = Literal[
    "Not applicable",
    "Pending",
    "Current",
    "Complete",
    "Failed",
    "Cancelled",
    "Not started",
    "Not reached",
    "Unknown",
]

RECORDED_STATE: dict[Status, PhaseState] = {
    Status.QUEUED: "Pending",
    Status.RUNNING: "Current",
    Status.COMPLETED: "Complete",
    Status.FAILED: "Failed",
    Status.CANCELLED: "Cancelled",
}


@dataclass(frozen=True, slots=True)
class PhaseIndicator:
    phase: IngestionPhase
    state: PhaseState


@dataclass(frozen=True, slots=True)
class JobProgress:
    refreshed_at: datetime
    phases: list[PhaseIndicator]
    queue_wait: timedelta | None
    elapsed: timedelta | None
    timeline: list[tuple[datetime, str]]
    dispatch: Literal["confirmed", "rejected", "unconfirmed"] | None


def cancelled_before_start(job: IngestionJob) -> bool:
    return (
        job.status == Status.CANCELLED and job.attempts == 0 and job.started_at is None
    )


def phase_indicators(job: IngestionJob) -> list[PhaseIndicator]:
    # Job 42 in chunk_only can advance from Prepare to Chunk. Embed is
    # outside the plan, even when the job finishes successfully.
    plan = resolve_phases(job.mode)
    previous = plan[: plan.index(job.phase)] if job.phase in plan else ()
    never_started = cancelled_before_start(job)
    indicators: list[PhaseIndicator] = []
    for phase in IngestionPhase:
        state: PhaseState
        if phase not in plan:
            state = "Not applicable"
        elif never_started:
            state = "Not started"
        elif job.status == Status.QUEUED or phase == job.phase:
            state = RECORDED_STATE[job.status]
        elif job.phase not in plan:
            state = "Unknown"
        elif phase in previous:
            state = "Complete"
        else:
            state = "Pending" if job.status == Status.RUNNING else "Not reached"
        indicators.append(PhaseIndicator(phase, state))
    return indicators


def job_progress(job: IngestionJob) -> JobProgress:
    refreshed_at = datetime.now(UTC)
    # Job 42 waited from creation to its first start, including any recovery.
    # A queued job is still waiting. Inline jobs have no dispatch to time.
    end = refreshed_at if job.status == Status.QUEUED else job.started_at
    if cancelled_before_start(job):
        end = job.cancelled_at
    wait = None
    if job.dispatch_attempts and end is not None and end >= job.created_at:
        wait = end - job.created_at

    # Recovery and dispatch can share 10:01:05. Stable sorting preserves
    # their order without inventing timestamps for earlier attempts.
    events = (
        (job.created_at, "Created"),
        (job.last_recovery_at, "Latest recovery"),
        (job.last_dispatch_at, "Latest dispatch"),
        (job.started_at, "Execution started"),
        (job.cancellation_requested_at, "Cancellation requested"),
        (job.cancelled_at, "Cancelled"),
        (job.finished_at, "Finished"),
    )
    timeline = [(at.astimezone(UTC), label) for at, label in events if at is not None]
    timeline.sort(key=lambda event: event[0])
    outcome = job.last_dispatch_outcome if job.dispatch_attempts else None
    return JobProgress(
        refreshed_at=refreshed_at,
        phases=phase_indicators(job),
        queue_wait=wait,
        elapsed=execution_duration(job, refreshed_at),
        timeline=timeline,
        dispatch=(
            outcome if outcome in ("confirmed", "rejected", "unconfirmed") else None
        ),
    )
