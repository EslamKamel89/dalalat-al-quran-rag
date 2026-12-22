"""Check active phases and commit cancellation, advancement and failure."""

from datetime import UTC, datetime

from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import get_article_job, lock_article_job


class IngestionCancelled(Exception):
    """The operator requested cancellation at a safe boundary."""


async def request_article_cancellation(
    session_factory: SessionFactory,
    *,
    job_id: int,
) -> IngestionJobStatus | None:
    """Request cancellation while preserving committed ingestion work."""

    title = "ArticleIngestion.request_article_cancellation"
    async with session_factory.begin() as session:
        # 1. Lock the exact article job before changing its lifecycle.
        # A concurrent recovery or worker claim must serialize here.
        job = await lock_article_job(session, job_id)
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


async def check_phase_entry(
    session_factory: SessionFactory, *, job_id: int, phase: IngestionPhase
) -> None:
    """Verify the locked job before starting the next phase."""
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)
        if not is_phase_active(job, phase):
            raise RuntimeError("Processing phase is not active")
        # Job 42 cancelled between PREPARE and CHUNK must not pin a model.
        check_cancellation(job)


def is_phase_active(
    job: IngestionJob,
    phase: IngestionPhase,
) -> bool:
    """Return whether the job can currently perform the requested phase."""
    from src.ingestion.services.ingestion import resolve_phases

    # Job 42 has already advanced to CHUNK.
    # A delayed PREPARE operation must no longer write its results.
    if (
        job.status != IngestionJobStatus.RUNNING
        or job.phase != phase
        or job.finished_at is not None
        or job.cancelled_at is not None
    ):
        return False

    # mode=CHUNK_ONLY permits SYNCHRONIZE, PREPARE and CHUNK.
    # An EMBED operation is invalid even if job.phase was set incorrectly.
    phases = resolve_phases(job.mode)
    if phase not in phases:
        return False

    # Job 42 must finish synchronization before processing local articles.
    # SYNCHRONIZE requires an incomplete inventory.
    if phase == IngestionPhase.SYNCHRONIZE:
        return not job.inventory_complete

    # Job 43 uses EMBED_ONLY to process previously persisted chunks.
    # It never contacts IOQS, so inventory_complete must remain False.
    if job.mode == IngestionMode.EMBED_ONLY:
        return not job.inventory_complete

    # Job 42 can PREPARE or CHUNK only after its inventory is complete.
    return job.inventory_complete


def check_cancellation(job: IngestionJob) -> None:
    # Job 42 has a committed request. Unwind before starting another operation.
    if job.cancellation_requested_at is not None:
        raise IngestionCancelled


async def cancel_ingestion_job(
    session_factory: SessionFactory, *, job_id: int, phase: IngestionPhase
) -> None:
    """Finalize the request after the interrupted transaction has rolled back."""
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)
        if not is_phase_active(job, phase) or job.cancellation_requested_at is None:
            return

        # Preserve the 10:01 request and record both terminal timestamps at 10:02.
        job.status = IngestionJobStatus.CANCELLED
        job.cancelled_at = job.finished_at = datetime.now(UTC)

    pr({"job_id": job_id, "phase": phase.value, "status": "cancelled"},
       "ArticleIngestion.cancel_ingestion_job")


async def finish_processing_phase(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
) -> None:
    """Advance one successfully drained local pass, including an empty pass."""
    from src.ingestion.services.ingestion import resolve_phases

    if phase == IngestionPhase.SYNCHRONIZE:
        raise ValueError("Synchronization requires inventory finalization")

    async with session_factory.begin() as session:
        # 1. A second PREPARE finisher for job_id=42 sees CHUNK after waiting.
        job = await get_article_job(session, job_id)
        if not is_phase_active(job, phase):
            raise RuntimeError("Processing phase is not active")

        # A request committed during PREPARE takes priority over advancement.
        check_cancellation(job)

        # 2. For job.mode=FULL, phase=PREPARE advances to CHUNK.
        phases = resolve_phases(job.mode)
        next_index = phases.index(phase) + 1
        if next_index < len(phases):
            job.phase = phases[next_index]
        else:
            # EMBED_ONLY ends at EMBED with inventory_complete still False.
            job.status = IngestionJobStatus.COMPLETED
            job.finished_at = datetime.now(UTC)
        status = job.status.value
        current_phase = job.phase.value

    pr(
        {
            "job_id": job_id,
            "finished_phase": phase.value,
            "phase": current_phase,
            "status": status,
        },
        "ArticleIngestion.finish_processing_phase",
    )


async def fail_ingestion_job(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
) -> None:
    """Fail only the expected active phase after a systemic error."""
    async with session_factory.begin() as session:
        # Job 42 already reached CHUNK. A delayed PREPARE error changes nothing.
        job = await get_article_job(session, job_id)
        if not is_phase_active(job, phase):
            return

        # A CHUNK failure retains job.phase, attempts and committed observations.
        job.status = IngestionJobStatus.FAILED
        job.finished_at = datetime.now(UTC)

    pr(
        {"job_id": job_id, "phase": phase.value, "status": "failed"},
        "ArticleIngestion.fail_ingestion_job",
    )
