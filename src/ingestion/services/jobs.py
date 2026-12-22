from datetime import UTC, datetime, timedelta
from time import perf_counter

from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.articles.repositories.storage import get_incompatible_builds
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import (
    claim_ingestion_job,
    get_article_job,
    lock_article_job,
    require_idle_inventory,
)
from src.retrieval.repositories.embeddings import (
    EmbeddingConfiguration,
    resolve_embedding_configuration,
)

SessionFactory = async_sessionmaker[AsyncSession]


def is_phase_active(
    job: IngestionJob,
    phase: IngestionPhase,
) -> bool:
    """Return whether the job can currently perform the requested phase."""
    from src.ingestion.services.ingestion import resolve_phases

    # Job 42 has already advanced to CHUNK.
    # A delayed PREPARE operation must no longer write its results.
    if job.status != IngestionJobStatus.RUNNING or job.phase != phase:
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


async def failed_article_mode(
    session_factory: SessionFactory,
    *,
    job_id: int,
) -> IngestionMode | None:
    """Read the immutable mode of a terminal failed article job."""
    async with session_factory.begin() as session:
        # Job 41 must be an article failure. A failed tag job yields None.
        job = await lock_article_job(session, job_id)
        if job is None or job.status != IngestionJobStatus.FAILED:
            return None
        return job.mode


async def start_ingestion_job(
    session_factory: SessionFactory,
    *,
    mode: IngestionMode,
    initial_phase: IngestionPhase,
    page_size: int,
    queue_only: bool = False,
) -> int:
    """Create a durable article job for queued or inline execution."""

    title = "ArticleIngestion.start_ingestion_job"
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
        # 2. A queued or running article job 41 prevents admission
        # of job 42 until job 41 reaches a terminal state.
        await require_idle_inventory(session)

        # 3. A manual sync_only request creates a QUEUED job.
        # Model defaults preserve attempts=0 and started_at=None.
        job = IngestionJob(
            source_type=SourceType.ARTICLE,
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
            "mode": mode.value,
            "phase": initial_phase.value,
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )

    return job_id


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


async def pin_embedding_configuration(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
    settings: Settings,
) -> EmbeddingConfiguration:
    """Serialize first selection and recover an existing pin independently of settings."""
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)
        if phase not in (
            IngestionPhase.CHUNK,
            IngestionPhase.EMBED,
        ) or not is_phase_active(job, phase):
            raise RuntimeError("Job cannot select an embedding configuration")
        # FULL job 42 must carry the CHUNK pin into EMBED. Never substitute
        # today's selector for a missing historical pin.
        if job.embedding_model_id is None:
            if phase == IngestionPhase.EMBED and job.mode != IngestionMode.EMBED_ONLY:
                raise RuntimeError("Missing chunking configuration pin")
            configuration = await resolve_embedding_configuration(
                session, selector=settings.active_embedding_model
            )
            job.embedding_model_id = configuration.id
        else:
            configuration = await resolve_embedding_configuration(
                session, model_id=job.embedding_model_id
            )
        if (
            phase == IngestionPhase.CHUNK
            and settings.chunk_size_tokens > configuration.max_input_tokens
        ):
            raise ValueError("Chunk size exceeds embedding model input limit")

    pr(
        {"job_id": job_id, "embedding_model_id": configuration.id},
        "ArticleIngestion.pin_embedding_configuration",
    )
    return configuration


async def report_incompatible_builds(
    session_factory: SessionFactory,
    *,
    job_id: int,
    configuration: EmbeddingConfiguration,
    batch_size: int,
) -> None:
    """Snapshot current mismatched builds for an independent embedding job."""
    if batch_size < 1:
        raise ValueError("Expected a positive batch size")
    after_id = None
    while True:
        async with session_factory.begin() as session:
            job = await get_article_job(session, job_id)
            if (
                job.mode != IngestionMode.EMBED_ONLY
                or not is_phase_active(job, IngestionPhase.EMBED)
                or job.embedding_model_id != configuration.id
            ):
                raise RuntimeError("Inactive or mismatched embedding job")
            rows = await get_incompatible_builds(
                session, model_id=configuration.id, after_id=after_id, limit=batch_size
            )
            if not rows:
                return
            for article_id, upstream_id, title, generation_id in rows:
                # Job 43 selects model 3. Article 17's generation 73 used model 2.
                # Keep the historical mismatch even after the article changes.
                key = (job_id, SourceType.ARTICLE, upstream_id)
                item = await session.get(IngestionJobItem, key, with_for_update=True)
                if item is None:
                    session.add(
                        IngestionJobItem(
                            job_id=job_id,
                            source_type=SourceType.ARTICLE,
                            upstream_id=upstream_id,
                            source_id=article_id,
                            title=title,
                            local_only=True,
                            failed=True,
                            failed_phase=IngestionPhase.EMBED,
                            incompatible_generation_id=generation_id,
                        )
                    )
                elif (
                    item.source_id != article_id
                    or item.incompatible_generation_id != generation_id
                ):
                    raise RuntimeError("Conflicting local embedding history")
            after_id = rows[-1][0]
        pr(
            {"job_id": job_id, "incompatible": len(rows)},
            "ArticleIngestion.report_incompatible_builds",
        )
