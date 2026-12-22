"""Dramatiq entry point: src.ingestion.workers.worker:broker."""

from collections.abc import Awaitable, Callable

import dramatiq
from dramatiq.middleware import AsyncIO

from src.articles.models.storage import SourceType
from src.core.config.settings import get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJob
from src.ingestion.services.dispatch import (
    ARTICLE_ACTOR_NAME,
    INGESTION_QUEUE_NAME,
    get_ingestion_broker,
)
from src.ingestion.services.jobs import claim_delivery

# Dramatiq imports broker at startup. The API and worker each cache their own
# RedisBroker using the same Redis namespace. Startup never reads queued jobs.
broker = get_ingestion_broker()
# Dramatiq starts one event loop at worker boot and stops it at shutdown.
broker.add_middleware(AsyncIO())

INGESTION_ACTOR_OPTIONS = {
    "broker": broker,
    "queue_name": INGESTION_QUEUE_NAME,
    # If job_id=42 fails, Dramatiq must not schedule another execution.
    "max_retries": 0,
    # A full scan can exceed ten minutes. Individual requests still time out.
    "time_limit": float("inf"),
}


# 9.4 will supply the coordinator. Until then, only isolated checks inject a handler.
article_handler: Callable[[SessionFactory, IngestionJob], Awaitable[None]] | None = None


@dramatiq.actor(
    actor_name=ARTICLE_ACTOR_NAME,
    **INGESTION_ACTOR_OPTIONS,
)
async def ingest_article(job_id: int) -> None:
    """Handle a job ID published to the article actor."""
    # A delivery of (42,) supplies job_id=42. Only this actor chooses ARTICLE.
    await process_delivery(job_id, source_type=SourceType.ARTICLE)


async def process_delivery(job_id: int, *, source_type: SourceType) -> None:
    """Enter the shared worker lifecycle for the actor's resource."""
    pr(
        {
            "status": "delivery_received",
            "job_id": job_id,
            "source_type": source_type.value,
        },
        "IngestionWorker.process_delivery",
    )
    # Jobs 42 and 43 share the worker loop but each gets its own engine and session_factory.
    engine = create_database_engine(get_settings())
    try:
        session_factory = create_session_factory(engine)
        await handle_delivery(session_factory, job_id=job_id, source_type=source_type)
    finally:
        # Release job 42's pool even when handle_delivery raises or is cancelled.
        await engine.dispose()


async def handle_delivery(
    session_factory: SessionFactory, *, job_id: int, source_type: SourceType
) -> None:
    """Handle one delivery using its own database resources."""
    # Never leave job 42 RUNNING when no matching executor is available.
    if source_type != SourceType.ARTICLE or article_handler is None:
        raise NotImplementedError("Ingestion execution is pending")

    job = await claim_delivery(session_factory, job_id=job_id, source_type=source_type)
    if job is None:
        # A duplicate delivery ends normally so Dramatiq can acknowledge it.
        return

    # Job 42 keeps its saved mode (for example, CHUNK_ONLY) after commit.
    await article_handler(session_factory, job)
