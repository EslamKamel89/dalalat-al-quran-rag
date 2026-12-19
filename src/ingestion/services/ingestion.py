import asyncio
from time import perf_counter

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.clients.ioqs import IOQSArticleClient
from src.articles.services.embedding import embed_articles
from src.articles.services.indexing import chunk_articles, prepare_articles
from src.articles.services.mirroring import synchronize_articles
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.services.jobs import (
    fail_ingestion_job,
    finish_processing_phase,
    start_ingestion_job,
    pin_embedding_configuration,
    report_incompatible_builds,
)
from src.retrieval.clients.embeddings import embedding_phase

SessionFactory = async_sessionmaker[AsyncSession]


def _resolve_phases(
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

    title = "ArticleIngestion.run_ingestion"
    started_at = perf_counter()

    # Example: mode = CHUNK_ONLY selects SYNCHRONIZE, PREPARE
    # and CHUNK. No embedding client is needed for this run.
    phases: tuple[IngestionPhase, ...] = _resolve_phases(mode)
    pr(
        {
            "status": "started",
            "mode": mode.value,
            "phases": [phase.value for phase in phases],
        },
        title,
    )

    # 1. Keep the committed ID even if cancellation arrives during job creation.
    phase = phases[0]
    creation = asyncio.create_task(
        start_ingestion_job(
            session_factory,
            mode=mode,
            initial_phase=phase,
            page_size=settings.ioqs_page_size,
        )
    )
    try:
        job_id = await asyncio.shield(creation)
    except asyncio.CancelledError:
        job_id = await creation
        await fail_ingestion_job(session_factory, job_id=job_id, phase=phase)
        raise

    configuration = None
    try:
        for index, phase in enumerate(phases):
            if phase == IngestionPhase.SYNCHRONIZE:
                # 2. Job 42 commits PREPARE before IOQS cleanup. A close error
                # now belongs to PREPARE. SYNC_ONLY is already terminal.
                async with httpx.AsyncClient() as http:
                    client = IOQSArticleClient(client=http, settings=settings)
                    await synchronize_articles(session_factory, client, job_id=job_id)
                    phase = phases[1] if len(phases) > 1 else phase
                continue

            # 3. EMBED_ONLY starts here without constructing an IOQS client.
            if phase == IngestionPhase.PREPARE:
                await prepare_articles(
                    session_factory, job_id=job_id, settings=settings
                )
            elif phase in (IngestionPhase.CHUNK, IngestionPhase.EMBED):
                # FULL job 42 resolves once at CHUNK and reuses the same
                # immutable configuration at EMBED. Job 43 selects independently.
                if configuration is None:
                    configuration = await pin_embedding_configuration(
                        session_factory, job_id=job_id, phase=phase, settings=settings
                    )
                if phase == IngestionPhase.CHUNK:
                    await chunk_articles(
                        session_factory,
                        job_id=job_id,
                        settings=settings,
                        configuration=configuration,
                    )
                else:
                    if mode == IngestionMode.EMBED_ONLY:
                        await report_incompatible_builds(
                            session_factory,
                            job_id=job_id,
                            configuration=configuration,
                            batch_size=settings.indexing_batch_size,
                        )
                    # Job 43 owns the adapter. No client opens until a valid batch exists.
                    async with embedding_phase(settings, configuration) as embed_batch:
                        await embed_articles(
                            session_factory,
                            job_id=job_id,
                            settings=settings,
                            configuration=configuration,
                            embed_batch=embed_batch,
                        )
            else:
                raise ValueError("Unsupported ingestion phase")

            # 4. Only a successful pass may advance. If cancelled during commit,
            # wait for our own transition before identifying the phase to fail.
            transition = asyncio.create_task(
                finish_processing_phase(session_factory, job_id=job_id, phase=phase)
            )
            try:
                await asyncio.shield(transition)
            except asyncio.CancelledError:
                await transition
                if index + 1 < len(phases):
                    phase = phases[index + 1]
                raise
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
    return job_id
