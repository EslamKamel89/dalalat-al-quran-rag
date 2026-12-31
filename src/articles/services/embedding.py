from src.articles.services.generation_activation import activate_generation
from src.articles.services.tokenization import article_chunk_rules
from src.articles.services.vector_storage import (
    load_embedding_page,
    record_embedding_failure,
    store_embedding_batch,
)
from src.core.config.settings import Settings
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.clients.embeddings import EmbedBatch
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.ingestion.services.embedding import (
    checked_embedding_input,
    embed_batches,
    has_valid_embedding,
    lock_chunk_embedding,
)


async def embed_articles(
    session_factory: SessionFactory,
    *,
    job_id: int,
    settings: Settings,
    configuration: EmbeddingConfiguration,
    embed_batch: EmbedBatch,
) -> None:
    """Store vectors and publish only complete generations for this pinned job."""
    size = settings.embedding_batch_size
    capacity = size * settings.embedding_concurrency
    cursor = 0
    while True:
        pending = []
        # 1. Job 43 can combine chunk 301 from article 17 with 407 from 18.
        async with session_factory.begin() as session:
            page = await load_embedding_page(
                session,
                job_id,
                configuration,
                cursor,
                capacity,
                discover=True,
            )
            if not page:
                return
            # Advance past the entire window, including cached or invalid chunks.
            cursor = page[-1].chunk_id
            for work in page:
                existing = await lock_chunk_embedding(
                    session, work.chunk_id, configuration
                )
                if has_valid_embedding(existing, configuration):
                    continue
                text = checked_embedding_input(
                    article_chunk_rules(
                        work.context, configuration.input_format_version
                    ),
                    configuration,
                    section=work.section,
                    content=work.content,
                    tokens=work.tokens,
                )
                if text is None:
                    await record_embedding_failure(session, job_id, work)
                    continue
                pending.append((work, text))
        # 2. Release PostgreSQL locks before sending at most one window.
        async for batch, vectors in embed_batches(
            session_factory,
            job_id=job_id,
            configuration=configuration,
            pending=pending,
            size=size,
            embed_batch=embed_batch,
        ):
            await store_embedding_batch(
                session_factory, job_id, configuration, batch, vectors
            )
        # 3. Include cached work. Job 44 can publish 73 after job 43 rolled back.
        for work in {w.generation_id: w for w in page}.values():
            await activate_generation(session_factory, job_id, configuration, work)
