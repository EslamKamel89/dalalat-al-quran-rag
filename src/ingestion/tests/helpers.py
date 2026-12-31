"""Inline article ingestion for tests that bypass the Dramatiq worker."""

from src.core.config.settings import Settings
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionMode
from src.ingestion.services.ingestion import execute_ingestion, resolve_phases
from src.ingestion.services.jobs import start_ingestion_job


async def run_ingestion(
    session_factory: SessionFactory,
    *,
    settings: Settings,
    mode: IngestionMode = IngestionMode.FULL,
) -> int:
    """Admit one running job and exercise the production executor without Redis."""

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
