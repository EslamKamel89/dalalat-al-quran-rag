import asyncio

import pytest
from sqlalchemy import text

from src.core.persistence.database import create_database_engine, create_session_factory
from src.core.tests.persistence.postgres import postgres_settings  # noqa: F401


@pytest.fixture
def database(postgres_settings):
    """Use real page commits on the disposable Compose database."""
    engine = create_database_engine(postgres_settings)
    sessions = create_session_factory(engine)

    async def reset():
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE retrieval_history, ingestion_jobs, ingestion_job_items, articles, "
                    "document_generations, document_chunks, chunk_embeddings"
                )
            )

            # Preserve system seeds across ingestion tests. Remove only
            # temporary fixture models after their dependent vectors are gone.
            await connection.execute(
                text("DELETE FROM embedding_models WHERE provider = 'fixture'")
            )

    with asyncio.Runner() as runner:
        try:
            runner.run(reset())
            yield runner.run, sessions
        finally:
            runner.run(engine.dispose())
