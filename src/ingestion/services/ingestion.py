import asyncio
from time import perf_counter

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.clients.ioqs import IOQSArticleClient
from src.articles.services.chunk_processing import chunk_articles
from src.articles.services.embedding import embed_articles
from src.articles.services.preparation import prepare_articles
from src.articles.services.synchronization import synchronize_articles
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.services.embedding_configuration import (
    pin_embedding_configuration,
    report_incompatible_builds,
)
from src.ingestion.services.job_lifecycle import (
    IngestionCancelled,
    cancel_ingestion_job,
    check_phase_entry,
    fail_ingestion_job,
    finish_processing_phase,
)
from src.ingestion.services.jobs import start_ingestion_job
from src.embeddings.clients.embeddings import embedding_phase
from src.embeddings.repositories.embeddings import EmbeddingConfiguration

SessionFactory = async_sessionmaker[AsyncSession]


def resolve_phases(
    mode: IngestionMode,
) -> tuple[IngestionPhase, ...]:
    """Return the ordered processing phases for an ingestion mode."""
    match mode:
        case IngestionMode.SYNC_ONLY:
            # Refresh the local mirror and stop.
            return (IngestionPhase.SYNCHRONIZE,)

        case IngestionMode.PREPARE_ONLY:
            # Refresh articles and persist sanitized HTML.
            # Newly prepared articles finish with CLEANED or SKIPPED.
            return (
                IngestionPhase.SYNCHRONIZE,
                IngestionPhase.PREPARE,
            )
        case IngestionMode.CHUNK_ONLY:
            # Job 42 prepares article 17 and stores its 12 chunks.
            # The generation remains inactive until embedding.
            return (
                IngestionPhase.SYNCHRONIZE,
                IngestionPhase.PREPARE,
                IngestionPhase.CHUNK,
            )
        case IngestionMode.EMBED_ONLY:
            # A later job processes article 17's existing 12 chunks
            # without fetching another IOQS inventory.
            return (IngestionPhase.EMBED,)
        case IngestionMode.FULL:
            # Fresh synchronization followed by all local processing
            # and embedding of eligible generations.
            return (
                IngestionPhase.SYNCHRONIZE,
                IngestionPhase.PREPARE,
                IngestionPhase.CHUNK,
                IngestionPhase.EMBED,
            )

        case _:
            raise ValueError("Unsupported ingestion mode")


async def run_ingestion(
    session_factory: SessionFactory,
    *,
    settings: Settings,
    mode: IngestionMode = IngestionMode.FULL,
) -> int:
    """Run the requested article ingestion phases and return the job ID."""

    # 1. Inline CHUNK_ONLY starts with SYNCHRONIZE and creates job_id=42 once.
    phase = resolve_phases(mode)[0]
    job_id = await start_ingestion_job(
        session_factory,
        mode=mode,
        initial_phase=phase,
        page_size=settings.ioqs_page_size,
    )

    # 2. Execute the job we just admitted and return its original ID.
    await execute_ingestion(
        session_factory, job_id=job_id, mode=mode, settings=settings
    )
    return job_id


async def execute_ingestion(
    session_factory: SessionFactory,
    *,
    job_id: int,
    mode: IngestionMode,
    settings: Settings,
) -> None:
    """Run a newly admitted or claimed job using its saved mode."""
    title = "ArticleIngestion.execute_ingestion"
    started_at = perf_counter()
    # 1. job_id=42, mode=CHUNK_ONLY selects SYNCHRONIZE, PREPARE and CHUNK.
    phases = resolve_phases(mode)
    pr(
        {
            "status": "started",
            "job_id": job_id,
            "mode": mode.value,
            "phases": [phase.value for phase in phases],
        },
        title,
    )

    configuration = None
    try:
        for phase in phases:
            await check_phase_entry(session_factory, job_id=job_id, phase=phase)

            if phase == IngestionPhase.SYNCHRONIZE:
                # 2. Job 42 already enters PREPARE during synchronization.
                await _synchronize_article_inventory(
                    session_factory, job_id=job_id, settings=settings
                )
                continue

            # 3. FULL job 42 carries the CHUNK model pin into EMBED.
            if configuration is None and phase in (
                IngestionPhase.CHUNK,
                IngestionPhase.EMBED,
            ):
                configuration = await pin_embedding_configuration(
                    session_factory, job_id=job_id, phase=phase, settings=settings
                )
            await _process_article_phase(
                session_factory,
                job_id=job_id,
                mode=mode,
                phase=phase,
                settings=settings,
                configuration=configuration,
            )

            # 4. Job 42 advances from PREPARE to CHUNK only after preparation succeeds.
            await finish_processing_phase(session_factory, job_id=job_id, phase=phase)
    except IngestionCancelled:
        # Job 42 stops normally. Task cancellation and failures still propagate.
        await cancel_ingestion_job(session_factory, job_id=job_id, phase=phase)
        return
    except (Exception, asyncio.CancelledError):
        await fail_ingestion_job(session_factory, job_id=job_id, phase=phase)
        raise

    pr(
        {
            "status": "completed",
            "job_id": job_id,
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )


async def _synchronize_article_inventory(
    session_factory: SessionFactory, *, job_id: int, settings: Settings
) -> None:
    async with httpx.AsyncClient() as http:
        client = IOQSArticleClient(client=http, settings=settings)
        await synchronize_articles(session_factory, client, job_id=job_id)


async def _process_article_phase(
    session_factory: SessionFactory,
    *,
    job_id: int,
    mode: IngestionMode,
    phase: IngestionPhase,
    settings: Settings,
    configuration: EmbeddingConfiguration | None,
) -> None:
    if phase == IngestionPhase.PREPARE:
        await prepare_articles(session_factory, job_id=job_id, settings=settings)
        return

    if configuration is None:
        raise RuntimeError("Missing embedding configuration")
    if phase == IngestionPhase.CHUNK:
        await chunk_articles(
            session_factory,
            job_id=job_id,
            settings=settings,
            configuration=configuration,
        )
        return

    if phase != IngestionPhase.EMBED:
        raise ValueError("Unsupported ingestion phase")
    if mode == IngestionMode.EMBED_ONLY:
        # Local job 43 reports incompatible builds without opening an IOQS client.
        await report_incompatible_builds(
            session_factory,
            job_id=job_id,
            configuration=configuration,
            batch_size=settings.indexing_batch_size,
        )
    async with embedding_phase(settings, configuration) as embed_batch:
        await embed_articles(
            session_factory,
            job_id=job_id,
            settings=settings,
            configuration=configuration,
            embed_batch=embed_batch,
        )
