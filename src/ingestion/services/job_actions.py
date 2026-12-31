"""Decide which actions are available from saved job state and recovery timing."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from src.articles.models.storage import SourceType
from src.core.config.settings import Settings
from src.ingestion.models.jobs import IngestionJob, IngestionJobStatus


@dataclass(frozen=True, slots=True)
class RecoveryEligibility:
    allowed: bool
    reason: str
    eligible_at: datetime | None = None


def recovery_eligibility(
    job: IngestionJob,
    settings: Settings,
    now: datetime,
    source_type: SourceType = SourceType.ARTICLE,
) -> RecoveryEligibility:
    """Use the same job evidence for the dashboard and the locked reservation."""
    if job.source_type != source_type:
        return RecoveryEligibility(
            False, f"Only {source_type.value} jobs support delivery recovery."
        )
    if job.status != IngestionJobStatus.QUEUED or job.finished_at is not None:
        return RecoveryEligibility(False, "Only queued jobs can be recovered.")
    if job.attempts != 0 or job.started_at is not None:
        return RecoveryEligibility(False, "Execution has already started.")
    if job.cancellation_requested_at is not None or job.cancelled_at is not None:
        return RecoveryEligibility(False, "Cancellation prevents another delivery.")

    # Created at 10:00 with 60s grace → eligible at 10:01. A recovery at
    # 10:01:05 adds its own cooldown, even if publication was rejected.
    eligible_at = job.created_at + timedelta(
        seconds=settings.ingestion_recovery_grace_seconds
    )
    reason = "Waiting for the initial delivery grace period."
    if job.last_recovery_at is not None:
        cooldown = job.last_recovery_at + timedelta(
            seconds=settings.ingestion_recovery_cooldown_seconds
        )
        if cooldown > eligible_at:
            eligible_at = cooldown
            reason = "Waiting for the recovery cooldown."
    if now < eligible_at:
        return RecoveryEligibility(False, reason, eligible_at)
    return RecoveryEligibility(True, "Ready to republish this queued job.", eligible_at)


@dataclass(frozen=True, slots=True)
class JobActions:
    """A missing reason means the operator can open that confirmation."""

    cancel_blocked: str | None
    replace_blocked: str | None


def job_actions(job: IngestionJob, blocking_job_id: int | None) -> JobActions:
    if job.source_type != SourceType.ARTICLE:
        return JobActions(
            "Only article jobs support cancellation.",
            "Only article jobs support replacement.",
        )

    cancel_blocked: str | None = None
    if (
        job.status not in (IngestionJobStatus.QUEUED, IngestionJobStatus.RUNNING)
        or job.finished_at
        or job.cancelled_at
    ):
        cancel_blocked = "Only queued or running jobs can be cancelled."
    elif job.cancellation_requested_at:
        cancel_blocked = "Cancellation is already pending."

    # A failed item alone does not qualify a completed job for replacement.
    replace_blocked: str | None = None
    if job.status != IngestionJobStatus.FAILED:
        replace_blocked = "Only failed jobs can be replaced."
    elif blocking_job_id is not None:
        replace_blocked = (
            f"Article job #{blocking_job_id} is active. Refresh after it finishes."
        )
    return JobActions(cancel_blocked, replace_blocked)
