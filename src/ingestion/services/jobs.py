"""Admit new jobs, select a failed job's mode and claim queued deliveries."""

from datetime import UTC, datetime
from time import perf_counter

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import (
    claim_ingestion_job,
    lock_ingestion_job,
    require_idle_inventory,
)


async def start_ingestion_job(
    session_factory: SessionFactory,
    *,
    mode: IngestionMode,
    initial_phase: IngestionPhase,
    page_size: int,
    queue_only: bool = False,
    source_type: SourceType = SourceType.ARTICLE,
) -> int:
    """Create a durable job for queued or inline execution."""

    title = "Ingestion.start_ingestion_job"
    started_at = perf_counter()

    # 1. CHUNK_ONLY starts with SYNCHRONIZE.
    # EMBED_ONLY starts with EMBED using previously stored chunks.
    expected_phase = (
        IngestionPhase.EMBED
        if mode == IngestionMode.EMBED_ONLY
        else IngestionPhase.SYNCHRONIZE
    )

    if initial_phase != expected_phase:
        raise ValueError("Initial ingestion phase does not match the mode")

    async with session_factory.begin() as session:
        # 2. Article job 41 blocks another article job. A tag job can still queue.
        await require_idle_inventory(session, source_type)

        # 3. A manual sync_only request creates a QUEUED job.
        # Model defaults preserve attempts=0 and started_at=None.
        job = IngestionJob(
            source_type=source_type,
            mode=mode,
            phase=initial_phase,
            status=IngestionJobStatus.QUEUED,
            page_size=page_size,
            created_at=datetime.now(UTC),
        )

        session.add(job)

        # 4. PostgreSQL assigns job.id=42 during the INSERT.
        # The transaction still owns the inventory lock.
        await session.flush()

        if job.id is None:
            raise RuntimeError("Missing ingestion job ID")

        job_id = job.id

        # 5. Background admission reserves publication attempt 1
        # in the same transaction that creates job 42.
        if queue_only:
            job.dispatch_attempts = 1
            job.last_dispatch_at = datetime.now(UTC)
            job.last_dispatch_outcome = None

        else:
            # Inline execution starts immediately without Redis.
            # attempts=1 and dispatch_attempts=0 remain independent.
            job.status = IngestionJobStatus.RUNNING
            job.started_at = datetime.now(UTC)
            job.attempts = 1

    # 6. The transaction has committed and released the inventory lock.
    # A separate worker session can now load queued job 42.
    pr(
        {
            "status": "queued" if queue_only else "started",
            "job_id": job_id,
            "source_type": source_type.value,
            "mode": mode.value,
            "phase": initial_phase.value,
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )

    return job_id


async def failed_job_mode(
    session_factory: SessionFactory,
    *,
    job_id: int,
    source_type: SourceType = SourceType.ARTICLE,
) -> IngestionMode | None:
    """Read the immutable mode of a terminal failed job."""
    async with session_factory.begin() as session:
        # Job 41 must be a failure for the requested resource.
        job = await lock_ingestion_job(session, job_id, source_type)
        if job is None or job.status != IngestionJobStatus.FAILED:
            return None
        return job.mode


async def claim_delivery(
    session_factory: SessionFactory,
    *,
    job_id: int,
    source_type: SourceType,
) -> IngestionJob | None:
    """Return the claimed job only after the transaction commits."""
    async with session_factory.begin() as session:
        job = await claim_ingestion_job(session, job_id=job_id, source_type=source_type)

    # Job 42 is now RUNNING. A duplicate delivery gets None and stops here.
    if job is None:
        pr({"status": "claim_skipped", "job_id": job_id}, "Ingestion.claim_delivery")
        return None

    pr(
        {"status": "claimed", "job_id": job_id, "source_type": source_type.value},
        "Ingestion.claim_delivery",
    )
    return job
