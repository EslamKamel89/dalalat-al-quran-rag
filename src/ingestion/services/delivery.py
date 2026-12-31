"""Record publication outcomes and reserve manual recovery attempts in PostgreSQL."""

from datetime import UTC, datetime

from src.articles.models.storage import SourceType
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.repositories.jobs import get_ingestion_job, lock_ingestion_job
from src.ingestion.services.job_actions import recovery_eligibility


async def record_dispatch_outcome(
    session_factory: SessionFactory,
    *,
    job_id: int,
    dispatch_attempt: int,
    outcome: str,
    source_type: SourceType = SourceType.ARTICLE,
) -> None:
    """Record the result of the current resource publication attempt."""
    title = "Ingestion.record_dispatch_outcome"

    # 1. Only recognized publication results belong in job history.
    # None is reserved for an attempt awaiting its outcome.
    if outcome not in {"confirmed", "rejected", "unconfirmed"}:
        raise ValueError("Invalid dispatch outcome")

    if dispatch_attempt <= 0:
        raise ValueError("Expected a positive dispatch attempt")

    async with session_factory.begin() as session:
        # 2. Lock job 42 before comparing the attempt number.
        # Manual recovery may already have reserved attempt 2.
        job = await get_ingestion_job(session, job_id, source_type)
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


async def reserve_job_recovery(
    session_factory: SessionFactory,
    *,
    settings: Settings,
    job_id: int,
    source_type: SourceType = SourceType.ARTICLE,
) -> int | None:
    """Reserve a manual recovery attempt for an unstarted job."""
    title = "Ingestion.reserve_job_recovery"
    async with session_factory.begin() as session:
        # 1. Lock the exact job requested by the operator.
        # Job 42 may have changed since the initial HTTP eligibility check.
        job = await lock_ingestion_job(session, job_id, source_type)
        if job is None:
            return None

        # 2. Read the current time after acquiring the lock.
        # Another recovery request may have committed while we waited.
        now = datetime.now(UTC)

        if not recovery_eligibility(job, settings, now, source_type).allowed:
            return None

        # 3. Job 42 originally had dispatch_attempts=1.
        # Its first accepted recovery reserves publication attempt 2.
        job.dispatch_attempts += 1
        job.last_dispatch_at = now
        job.last_dispatch_outcome = None

        job.recovery_attempts += 1
        job.last_recovery_at = now

        dispatch_attempt = job.dispatch_attempts
        recovery_attempt = job.recovery_attempts
    # 4. The transaction committed and released the row lock.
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
