"""Check active phases and commit cancellation, advancement and failure."""

from datetime import UTC, datetime

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import get_ingestion_job


class IngestionCancelled(Exception):
    """The operator requested cancellation at a safe boundary."""


async def check_phase_entry(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
    source_type: SourceType = SourceType.ARTICLE,
) -> None:
    """Verify the locked job before starting the next phase."""
    async with session_factory.begin() as session:
        job = await get_ingestion_job(session, job_id, source_type)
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

    # Job 42 must finish synchronization before processing local records.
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
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
    source_type: SourceType = SourceType.ARTICLE,
) -> None:
    """Finalize the request after the interrupted transaction has rolled back."""
    async with session_factory.begin() as session:
        job = await get_ingestion_job(session, job_id, source_type)
        if not is_phase_active(job, phase) or job.cancellation_requested_at is None:
            return

        # Preserve the 10:01 request and record both terminal timestamps at 10:02.
        job.status = IngestionJobStatus.CANCELLED
        job.cancelled_at = job.finished_at = datetime.now(UTC)

    pr(
        {"job_id": job_id, "phase": phase.value, "status": "cancelled"},
        "Ingestion.cancel_ingestion_job",
    )


async def finish_processing_phase(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
    source_type: SourceType = SourceType.ARTICLE,
) -> None:
    """Advance one successfully drained local pass, including an empty pass."""
    from src.ingestion.services.ingestion import resolve_phases

    if phase == IngestionPhase.SYNCHRONIZE:
        raise ValueError("Synchronization requires inventory finalization")

    async with session_factory.begin() as session:
        # 1. A second PREPARE finisher for job_id=42 sees CHUNK after waiting.
        job = await get_ingestion_job(session, job_id, source_type)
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
        "Ingestion.finish_processing_phase",
    )


async def fail_ingestion_job(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
    source_type: SourceType = SourceType.ARTICLE,
) -> None:
    """Fail only the expected active phase after a systemic error."""
    async with session_factory.begin() as session:
        # Job 42 already reached CHUNK. A delayed PREPARE error changes nothing.
        job = await get_ingestion_job(session, job_id, source_type)
        if not is_phase_active(job, phase):
            return

        # A CHUNK failure retains job.phase, attempts and committed observations.
        job.status = IngestionJobStatus.FAILED
        job.finished_at = datetime.now(UTC)

    pr(
        {"job_id": job_id, "phase": phase.value, "status": "failed"},
        "Ingestion.fail_ingestion_job",
    )
