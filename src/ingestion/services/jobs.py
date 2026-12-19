from datetime import UTC, datetime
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
from src.ingestion.repositories.jobs import get_article_job, require_idle_inventory
from src.retrieval.repositories.embeddings import EmbeddingConfiguration, resolve_embedding_configuration

SessionFactory = async_sessionmaker[AsyncSession]


def is_phase_active(
    job: IngestionJob,
    phase: IngestionPhase,
) -> bool:
    """Return whether the job can currently perform the requested phase."""
    from src.ingestion.services.ingestion import _resolve_phases

    # Job 42 has already advanced to CHUNK.
    # A delayed PREPARE operation must no longer write its results.
    if job.status != IngestionJobStatus.RUNNING or job.phase != phase:
        return False

    # mode=CHUNK_ONLY permits SYNCHRONIZE, PREPARE and CHUNK.
    # An EMBED operation is invalid even if job.phase was set incorrectly.
    phases = _resolve_phases(job.mode)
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


async def start_ingestion_job(
    session_factory: SessionFactory,
    *,
    mode: IngestionMode,
    initial_phase: IngestionPhase,
    page_size: int,
) -> int:
    """Create and commit a running article ingestion job."""
    title = "ArticleIngestion.start_ingestion_job"
    started_at = perf_counter()

    # CHUNK_ONLY starts with SYNCHRONIZE.
    # EMBED_ONLY starts with EMBED because its chunks already exist locally.
    expected_phase = (
        IngestionPhase.EMBED
        if mode == IngestionMode.EMBED_ONLY
        else IngestionPhase.SYNCHRONIZE
    )

    if initial_phase != expected_phase:
        raise ValueError("Initial ingestion phase does not match the mode")

    async with session_factory.begin() as session:
        # If job 41 is still running, reject job 42 before inserting it.
        # The inventory lock serializes competing creation attempts.
        await require_idle_inventory(session)
        job = IngestionJob(
            source_type=SourceType.ARTICLE,
            mode=mode,
            phase=initial_phase,
            status=IngestionJobStatus.QUEUED,
            page_size=page_size,
            created_at=datetime.now(UTC),
        )

        session.add(job)
        # PostgreSQL assigns job.id=42 during the INSERT.
        # flush() makes it available inside this transaction.
        await session.flush()

        if job.id is None:
            raise RuntimeError("Missing ingestion job ID")

        job_id = job.id
        # Job 42 begins its first execution attempt.
        # inventory_complete remains False, including for EMBED_ONLY.
        job.status = IngestionJobStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.attempts = 1
    # The transaction has committed. A fresh session can now load job 42.
    pr(
        {
            "status": "started",
            "job_id": job_id,
            "mode": mode.value,
            "phase": initial_phase.value,
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )
    return job_id


async def finish_processing_phase(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
) -> None:
    """Advance one successfully drained local pass, including an empty pass."""
    from src.ingestion.services.ingestion import _resolve_phases

    if phase == IngestionPhase.SYNCHRONIZE:
        raise ValueError("Synchronization requires inventory finalization")

    async with session_factory.begin() as session:
        # 1. A second PREPARE finisher for job_id=42 sees CHUNK after waiting.
        job = await get_article_job(session, job_id)
        if not is_phase_active(job, phase):
            raise RuntimeError("Processing phase is not active")

        # 2. For job.mode=FULL, phase=PREPARE advances to CHUNK.
        phases = _resolve_phases(job.mode)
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
        {"job_id": job_id, "finished_phase": phase.value, "phase": current_phase,
         "status": status},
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
