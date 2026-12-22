"""Admit queued article jobs and publish committed dispatch attempts."""

from sqlalchemy.exc import SQLAlchemyError

from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionMode
from src.ingestion.services.delivery import record_dispatch_outcome
from src.ingestion.services.dispatch import (
    ArticleDispatchError,
    ArticleDispatchRejectedError,
    dispatch_article_ingestion,
)
from src.ingestion.services.ingestion import resolve_phases
from src.ingestion.services.jobs import start_ingestion_job


async def admit_and_publish(
    mode: IngestionMode,
    settings: Settings,
    session_factory: SessionFactory,
) -> tuple[int, str]:
    """Return the committed job ID and its first publication outcome."""
    # FULL restarts at SYNCHRONIZE. EMBED_ONLY starts at EMBED.
    initial_phase = resolve_phases(mode)[0]

    # Commit job 42 as QUEUED with attempts=0.
    # The worker will establish started_at during its first attempt.
    job_id = await start_ingestion_job(
        session_factory,
        mode=mode,
        initial_phase=initial_phase,
        page_size=settings.ioqs_page_size,
        queue_only=True,
    )

    # Job 42 is committed with dispatch_attempts=1.
    # Recovery will reuse this publisher with a later attempt number.
    outcome = await publish_article_job(
        session_factory,
        job_id=job_id,
        dispatch_attempt=1,
    )
    return job_id, outcome


async def publish_article_job(
    session_factory: SessionFactory,
    *,
    job_id: int,
    dispatch_attempt: int,
) -> str:
    """Publish an admitted job and report its delivery outcome."""

    title = "Ingestion.publish_article_job"

    # 1. Initial admission publishes job 42 using attempt 1.
    # Manual recovery republishes job 42 using attempt 2.
    try:
        await dispatch_article_ingestion(job_id)

    except ArticleDispatchError as exc:
        # Redis may explicitly reject publication or leave
        # delivery uncertain after a connection timeout.
        outcome = (
            "rejected"
            if isinstance(exc, ArticleDispatchRejectedError)
            else "unconfirmed"
        )

    else:
        # Redis acknowledged publication, independently of whether
        # the worker has already started processing job 42.
        outcome = "confirmed"

    # 2. Persist the result against its reserved attempt number.
    # A delayed result from attempt 1 cannot overwrite attempt 2.
    try:
        await record_dispatch_outcome(
            session_factory,
            job_id=job_id,
            dispatch_attempt=dispatch_attempt,
            outcome=outcome,
        )

    except (SQLAlchemyError, OSError) as exc:
        # Job 42 and its publication reservation are already committed.
        # A database outage here must not trigger another publication.
        pr(
            {
                "status": "dispatch_outcome_persistence_failed",
                "job_id": job_id,
                "dispatch_attempt": dispatch_attempt,
                "outcome": outcome,
                "error_type": type(exc).__name__,
            },
            title,
        )

    # 3. A failed or uncertain publication retains its original job ID.
    if outcome != "confirmed":
        pr(
            {
                "status": "dispatch_failed",
                "job_id": job_id,
                "dispatch_attempt": dispatch_attempt,
                "outcome": outcome,
            },
            title,
        )
        return outcome

    # 4. Both admission and manual recovery report confirmed delivery.
    pr(
        {
            "status": "accepted",
            "job_id": job_id,
            "dispatch_attempt": dispatch_attempt,
        },
        title,
    )

    return outcome
