"""Operator requests to cancel or repair an article job."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, status

from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactoryDep
from src.ingestion.schemas.articles import (
    ArticleCancellationAccepted,
    ArticleRepairRequest,
    ArticleRepairResult,
)
from src.ingestion.services.job_control import (
    repair_article_job,
    request_article_cancellation,
)

router = APIRouter()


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


@router.post("/jobs/{job_id}/repair")
async def repair_article_ingestion(
    job_id: Annotated[int, Path(gt=0, lt=2**63)],
    payload: ArticleRepairRequest,
    session_factory: SessionFactoryDep,
) -> ArticleRepairResult:
    """Close an abandoned job only after the operator confirms worker termination."""
    # 1. Only the operator can confirm termination. Job 42's age is insufficient.
    if not payload.worker_stopped:
        raise HTTPException(
            status_code=422, detail="Confirm worker termination before repair."
        )

    # 2. A cancellation requested while the dialog was open takes priority.
    result = await repair_article_job(session_factory, job_id=job_id)
    # 3. A second POST for job 42 sees the terminal state and changes nothing.
    if result is None:
        raise HTTPException(
            status_code=409, detail="Article job is not eligible for repair."
        )
    return ArticleRepairResult(job_id=job_id, status=result)
