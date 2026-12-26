import asyncio

from src.articles.services.generation_activation import activate_generation
from src.articles.services.tokenization import build_embedding_input, count_tokens
from src.articles.services.vector_storage import (
    EmbeddingWork,
    has_valid_embedding,
    load_embedding_page,
    record_embedding_failure,
    store_embedding_batch,
)
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.services.job_lifecycle import check_phase_entry
from src.embeddings.clients.embeddings import (
    EmbedBatch,
    EmbeddingResponseError,
    EmbeddingResult,
)
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    validate_vector,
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
    # Maximum texts per API request
    size = settings.embedding_batch_size
    # Maximum chunks fetched in one processing window
    capacity = size * settings.embedding_concurrency
    # Last examined database chunk ID
    cursor = 0
    # Chunks requiring new embeddings and their prepared text
    pending = []
    while True:
        # 1. Job 43 can combine chunk 301 from article 17 with 407 from 18.
        async with session_factory.begin() as session:
            page: list[EmbeddingWork] = await load_embedding_page(
                session,
                job_id,
                configuration,
                cursor,
                capacity - len(pending),
                discover=True,
            )
            for work in page:
                cursor = work.chunk_id
                if await has_valid_embedding(session, work.chunk_id, configuration):
                    continue
                text = build_embedding_input(
                    input_format_version=configuration.input_format_version,
                    article_title=work.title,
                    section=work.section,
                    content=work.content,
                )
                tokens = count_tokens(text, encoding=configuration.encoding)
                if (
                    not work.content.strip()
                    or tokens != work.tokens
                    or tokens > configuration.max_input_tokens
                ):
                    await record_embedding_failure(session, job_id, work)
                    continue
                pending.append((work, text))
        if not page:
            return
        # 2. Release PostgreSQL locks before sending at most one window.
        batches = [pending[i : i + size] for i in range(0, len(pending), size)]
        # Job 43 may have been cancelled during selection. Once dispatched,
        # account for both concurrent batches before attempting activation.
        if batches:
            await check_phase_entry(
                session_factory, job_id=job_id, phase=IngestionPhase.EMBED
            )
        results = await asyncio.gather(
            *(
                _request_vectors(
                    embed_batch, [text for _, text in batch], configuration.dimensions
                )
                for batch in batches
            ),
            return_exceptions=True,
        )
        # 3. Request-local indices never cross batches, even if batch 2 finished first.
        for batch, vectors in zip(batches, results, strict=True):
            if isinstance(vectors, BaseException):
                raise vectors
            await store_embedding_batch(
                session_factory,
                job_id,
                configuration,
                [work for work, _ in batch],
                vectors,
            )
        pr(
            {"job_id": job_id, "chunks": len(pending), "batches": len(batches)},
            "ArticleIngestion.embed_articles",
        )
        # 4. Include cached work. Job 44 can publish 73 after job 43 rolled back.
        for work in {w.generation_id: w for w in page}.values():
            await activate_generation(session_factory, job_id, configuration, work)
        pending.clear()


async def _request_vectors(
    embed_batch: EmbedBatch, texts: list[str], dimensions: int
) -> list[list[float]] | None:
    try:
        results = await embed_batch(texts)
    except (TimeoutError, EmbeddingResponseError):
        return None
    if not isinstance(results, list) or len(results) != len(texts):
        return None
    ordered = {}
    for result in results:
        if (
            not isinstance(result, EmbeddingResult)
            or type(result.index) is not int
            or result.index in ordered
            or not 0 <= result.index < len(texts)
            or not isinstance(result.vector, list)
            or any(type(v) not in (int, float) for v in result.vector)
        ):
            return None
        try:
            ordered[result.index] = validate_vector(result.vector, dimensions)
        except (ValueError, OverflowError):
            return None
    return [ordered[i] for i in range(len(texts))]
