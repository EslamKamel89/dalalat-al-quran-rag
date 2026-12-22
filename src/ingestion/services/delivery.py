"""Record publication outcomes and reserve manual recovery attempts in PostgreSQL."""

from datetime import UTC, datetime, timedelta

from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobStatus
from src.ingestion.repositories.jobs import get_article_job, lock_article_job


async def record_dispatch_outcome(
    session_factory: SessionFactory,
    *,
    job_id: int,
    dispatch_attempt: int,
    outcome: str,
) -> None:
    """Record the result of the current article publication attempt."""
    title = "ArticleIngestion.record_dispatch_outcome"

    # 1. Only recognized publication results belong in job history.
    # None is reserved for an attempt awaiting its outcome.
    if outcome not in {"confirmed", "rejected", "unconfirmed"}:
        raise ValueError("Invalid dispatch outcome")

    if dispatch_attempt <= 0:
        raise ValueError("Expected a positive dispatch attempt")

    async with session_factory.begin() as session:
        # 2. Lock job 42 before comparing the attempt number.
        # Manual recovery may already have reserved attempt 2.
        job = await get_article_job(session, job_id)
        # 3. A delayed timeout from attempt 1 must never overwrite
        # the result of a newer publication attempt.
        if job.dispatch_attempts != dispatch_attempt:
            pr(
                {
                    "status": "superseded_dispatch",
                    "job_id": job_id,
                    "dispatch_attempt": dispatch_attempt,
                    "current_attempt": job.dispatch_attempts,
                },
                title,
            )
            return
        # 4. An already recorded result remains immutable.
        # Repeated confirmation of attempt 2 changes nothing.
        if job.last_dispatch_outcome is not None:
            return
        # 5. Attempt 2 received confirmation from Redis.
        # Preserve worker status, execution attempts and timestamps.
        job.last_dispatch_outcome = outcome

    pr(
        {
            "status": "dispatch_outcome_recorded",
            "job_id": job_id,
            "dispatch_attempt": dispatch_attempt,
            "outcome": outcome,
        },
        title,
    )


async def reserve_article_recovery(
    session_factory: SessionFactory,
    *,
    settings: Settings,
    job_id: int,
) -> int | None:
    """Reserve a manual recovery attempt for an unstarted article job."""
    title = "ArticleIngestion.reserve_article_recovery"
    async with session_factory.begin() as session:
        # 1. Lock the exact job requested by the operator.
        # Job 42 may have changed since the initial HTTP eligibility check.
        job = await lock_article_job(session, job_id)
        if job is None:
            return None

        # 2. Read the current time after acquiring the lock.
        # Another recovery request may have committed while we waited.
        now = datetime.now(UTC)

        # 3. Job 42 must still be waiting for its first execution.
        # If a worker has claimed it, queued recovery is no longer allowed.
        if (
            job.status != IngestionJobStatus.QUEUED
            or job.attempts != 0
            or job.started_at is not None
            or job.finished_at is not None
        ):
            return None

        # 4. Cancellation requested at 10:01 prevents a recovery
        # request arriving at 10:02 from reviving job 42.
        if job.cancellation_requested_at is not None or job.cancelled_at is not None:
            return None

        # 5. With a 60-second grace period, job 42 created at
        # 10:00 becomes eligible at exactly 10:01.
        eligible_at = job.created_at + timedelta(
            seconds=settings.ingestion_recovery_grace_seconds,
        )

        if now < eligible_at:
            return None

        # 6. A recovery accepted at 10:01 starts its own cooldown.
        # With a 60-second interval, another is eligible at 10:02.
        if job.last_recovery_at is not None:
            next_recovery_at = job.last_recovery_at + timedelta(
                seconds=settings.ingestion_recovery_cooldown_seconds,
            )

            if now < next_recovery_at:
                return None
        # 7. Job 42 originally had dispatch_attempts=1.
        # Its first accepted recovery reserves publication attempt 2.
        job.dispatch_attempts += 1
        job.last_dispatch_at = now
        job.last_dispatch_outcome = None

        job.recovery_attempts += 1
        job.last_recovery_at = now

        dispatch_attempt = job.dispatch_attempts
        recovery_attempt = job.recovery_attempts
    # 8. The transaction committed and released the row lock.
    # Redis publication can now proceed without holding the lock.
    pr(
        {
            "status": "recovery_reserved",
            "job_id": job_id,
            "dispatch_attempt": dispatch_attempt,
            "recovery_attempt": recovery_attempt,
        },
        title,
    )

    return dispatch_attempt
