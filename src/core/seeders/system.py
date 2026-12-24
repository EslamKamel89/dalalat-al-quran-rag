"""Install immutable system data after Alembic has reached head."""

import asyncio

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.core.config.settings import get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory
from src.embeddings.models.embeddings import EmbeddingModel


async def seed_system() -> None:
    engine = create_database_engine(get_settings())
    try:
        sessions = create_session_factory(engine)
        async with sessions.begin() as session:
            # A conflicting selector rolls back even a newly inserted legacy row.
            await seed_embedding_models(session)
        pr("System data verified", "seed_system")
    finally:
        await engine.dispose()


async def seed_embedding_models(session: AsyncSession) -> None:
    """Insert missing defaults without changing historical model identities."""
    defaults = {
        None: {
            "input_format_version": "1",
            "document_input": "plain_chunk_text",
            "query_input": "plain_query_text",
        },
        "openai-large-v1": {
            "encoding": "cl100k_base",
            "max_input_tokens": 8192,
            "input_format_version": "v1",
        },
    }
    for key, configuration in defaults.items():
        values = dict(
            configuration_key=key,
            provider="openai",
            model_name="text-embedding-3-large",
            dimensions=3072,
            version="1",
            configuration=configuration,
        )
        # An existing openai-large-v1 at ID 9 keeps ID 9 on every run.
        exact = select(EmbeddingModel).filter_by(**values)
        if (await session.exec(exact)).one_or_none() is not None:
            continue

        # A concurrent insert is safe only if both key and full configuration match.
        statement = insert(EmbeddingModel).values(**values).on_conflict_do_nothing()
        await session.execute(statement)
        if (await session.exec(exact)).one_or_none() is None:
            raise ValueError(f"Conflicting embedding configuration: {key or 'legacy'}")


if __name__ == "__main__":
    asyncio.run(seed_system())
