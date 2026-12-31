"""Apply operator cancellation and repair requests under the job lock."""

from datetime import UTC, datetime

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobStatus, RepairStatus
from src.ingestion.repositories.jobs import lock_ingestion_job


async def request_job_cancellation(
    session_factory: SessionFactory,
    *,
    job_id: int,
    source_type: SourceType = SourceType.ARTICLE,
) -> IngestionJobStatus | None:
    """Request cancellation while preserving committed ingestion work."""

    title = "Ingestion.request_job_cancellation"
    async with session_factory.begin() as session:
        # 1. Lock the exact job before changing its lifecycle.
        # A concurrent recovery or worker claim must serialize here.
        job = await lock_ingestion_job(session, job_id, source_type)
        if job is None:
            return None
        # 2. COMPLETED, FAILED and CANCELLED jobs retain their history.
        # Only queued or running work can accept cancellation.
        if job.status not in (
            IngestionJobStatus.QUEUED,
            IngestionJobStatus.RUNNING,
        ):
            return None

        if job.finished_at is not None or job.cancelled_at is not None:
            return None

        now = datetime.now(UTC)

        # 3. Preserve the first accepted cancellation timestamp.
        # A repeated request at 10:02 must retain the original
        # request recorded at 10:01.
        if job.cancellation_requested_at is None:
            job.cancellation_requested_at = now

        # 4. Queued job 42 has no active worker operation to finish.
        # Cancellation takes effect immediately in this transaction.
        if job.status == IngestionJobStatus.QUEUED:
            job.status = IngestionJobStatus.CANCELLED
            job.cancelled_at = now
            job.finished_at = now

        # 5. Running job 43 retains RUNNING and its current phase.
        # Its worker will observe cancellation at a safe checkpoint.
        job_status = job.status

    # 6. Report only committed cancellation state.
    pr(
        {
            "status": (
                "cancelled"
                if job_status == IngestionJobStatus.CANCELLED
                else "cancellation_requested"
            ),
            "job_id": job_id,
            "job_status": job_status.value,
        },
        title,
    )

    return job_status


async def repair_ingestion_job(
    session_factory: SessionFactory,
    *,
    job_id: int,
    source_type: SourceType = SourceType.ARTICLE,
) -> RepairStatus | None:
    """Close an abandoned job after confirmed worker termination."""
    async with session_factory.begin() as session:
        job = await lock_ingestion_job(session, job_id, source_type)
        if (
            job is None
            or job.status != IngestionJobStatus.RUNNING
            or job.finished_at is not None
            or job.cancelled_at is not None
        ):
            return None

        # Job 42 keeps its phase and committed pages. A 10:01 request survives
        # repair at 10:05, when cancelled_at and finished_at become equal.
        job.finished_at = datetime.now(UTC)
        result: RepairStatus = IngestionJobStatus.FAILED
        if job.cancellation_requested_at is not None:
            job.cancelled_at = job.finished_at
            result = IngestionJobStatus.CANCELLED
        job.status = result

    pr(
        {"job_id": job_id, "status": result.value},
        "Ingestion.repair_ingestion_job",
    )
    return result
