from fastapi import APIRouter, HTTPException, Request, status

from src.core.config.dependencies import SettingsDep
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactoryDep
from src.ingestion.models.jobs import IngestionMode
from src.ingestion.repositories.jobs import ArticleIngestionBusyError
from src.ingestion.schemas.articles import (
    ArticleCancellationAccepted,
    ArticleIngestionAccepted,
    ArticleIngestionRequest,
)
from src.ingestion.services.delivery import reserve_article_recovery
from src.ingestion.services.job_lifecycle import request_article_cancellation
from src.ingestion.services.jobs import failed_article_mode
from src.ingestion.services.publication import admit_and_publish, publish_article_job

router = APIRouter(
    prefix="/ingestion/articles",
    tags=["Ingestion"],
)


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Session CSRF check failed"},
        409: {"description": "Article ingestion already active"},
        503: {"description": "Authentication or ingestion dispatch unavailable"},
    },
)
async def enqueue_article_ingestion(
    payload: ArticleIngestionRequest,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
) -> ArticleIngestionAccepted:
    """Admit and dispatch a durable article ingestion job."""

    return await _submit_article_ingestion(payload.mode, settings, session_factory)


@router.post(
    "/jobs/{job_id}/replace",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Session CSRF check failed"},
        409: {"description": "Job cannot be replaced or ingestion already active"},
        503: {"description": "Authentication or replacement dispatch unavailable"},
    },
)
async def replace_article_ingestion(
    request: Request,
    job_id: int,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
) -> ArticleIngestionAccepted:
    """Start a separate job using the failed article job's saved mode."""
    # 1. /jobs/41/replace accepts no override such as ?mode=full.
    if await request.body() or request.query_params:
        raise HTTPException(422, "Replacement accepts only the job ID.")

    # 2. Job 41 failed in EMBED, but its saved mode may be FULL.
    mode = await failed_article_mode(session_factory, job_id=job_id)
    if mode is None:
        pr(
            {"status": "replacement_ineligible", "job_id": job_id},
            "Ingestion.replace_article_ingestion",
        )
        raise HTTPException(
            409, "Article ingestion job is not eligible for replacement."
        )

    # 3. Normal admission creates job 42 without copying job 41's checkpoints.
    return await _submit_article_ingestion(mode, settings, session_factory)


async def _submit_article_ingestion(
    mode: IngestionMode,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
) -> ArticleIngestionAccepted:
    """Use the same exclusive admission and publication for both entry points."""
    title = "Ingestion.admit_and_publish"

    try:
        job_id, outcome = await admit_and_publish(mode, settings, session_factory)
    except ArticleIngestionBusyError as exc:
        # Job 41 is still queued or running.
        # Reject this request without creating another job.
        pr(
            {
                "status": "admission_rejected",
                "mode": mode.value,
            },
            title,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An article ingestion job is already queued or running.",
        ) from exc

    return _publication_response(job_id, outcome)


def _publication_response(job_id: int, outcome: str) -> ArticleIngestionAccepted:
    """Keep the committed ID in both accepted and failed dispatch responses."""
    if outcome != "confirmed":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Article ingestion dispatch failed.",
                "job_id": job_id,
                "dispatch_outcome": outcome,
            },
        )

    return ArticleIngestionAccepted(job_id=job_id)


@router.post(
    "/jobs/{job_id}/recover",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Session CSRF check failed"},
        409: {"description": "Job is not eligible for recovery"},
        503: {"description": "Authentication or recovery dispatch unavailable"},
    },
)
async def recover_article_ingestion(
    request: Request,
    job_id: int,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
) -> ArticleIngestionAccepted:
    """Recover the requested article job using its saved configuration."""

    title = "Ingestion.recover_article_ingestion"

    # 1. POST /ingestion/articles/jobs/42/recover selects job 42.
    # Its persisted mode and checkpoints remain authoritative.
    if await request.body() or request.query_params:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Recovery accepts only the job ID.",
        )

    # 2. Lock job 42 and recheck its eligibility.
    # Its first accepted recovery reserves dispatch attempt 2.
    dispatch_attempt = await reserve_article_recovery(
        session_factory,
        settings=settings,
        job_id=job_id,
    )

    # 3. A second operator requesting recovery during the cooldown
    # receives 409 without another publication or counter increment.
    if dispatch_attempt is None:
        pr(
            {
                "status": "recovery_ineligible",
                "job_id": job_id,
            },
            title,
        )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Article ingestion job is not eligible for recovery.",
        )

    # 4. The reservation committed and released its PostgreSQL lock.
    # Republish job 42 using attempt 2 and record its delivery outcome.
    outcome = await publish_article_job(
        session_factory,
        job_id=job_id,
        dispatch_attempt=dispatch_attempt,
    )
    return _publication_response(job_id, outcome)


@router.post(
    "/jobs/{job_id}/cancel",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Session CSRF check failed"},
        409: {"description": "Job is not eligible for cancellation"},
        503: {"description": "Authentication unavailable"},
    },
)
async def cancel_article_ingestion(
    request: Request,
    job_id: int,
    session_factory: SessionFactoryDep,
) -> ArticleCancellationAccepted:
    """Request cancellation of the specified article ingestion job."""

    title = "Ingestion.cancel_article_ingestion"
    # 1. POST /ingestion/articles/jobs/42/cancel targets job 42.
    # The operator cannot modify its mode or execution checkpoints.
    if await request.body() or request.query_params:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cancellation accepts only the job ID.",
        )

    # 2. Lock job 42 and persist its cancellation request.
    # A queued job stops immediately. A running job remains active
    # until its worker reaches a safe checkpoint.
    job_status = await request_article_cancellation(
        session_factory,
        job_id=job_id,
    )
    # 3. Terminal and unrelated jobs retain their existing history.
    if job_status is None:
        pr(
            {
                "status": "cancellation_ineligible",
                "job_id": job_id,
            },
            title,
        )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Article ingestion job is not eligible for cancellation.",
        )
    # 4. Job 42 returns its committed status after cancellation.
    return ArticleCancellationAccepted(
        job_id=job_id,
        status=job_status,
    )
