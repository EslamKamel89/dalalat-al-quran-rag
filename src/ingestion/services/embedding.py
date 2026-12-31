"""Rebuild pinned inputs and validate bounded windows of embedding requests."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from itertools import batched

from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.clients.embeddings import (
    EmbedBatch,
    EmbeddingResponseError,
    EmbeddingResult,
)
from src.embeddings.models.embeddings import ChunkEmbedding
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    validate_vector,
)
from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.services.chunk_rules import ChunkRules
from src.ingestion.services.job_lifecycle import check_phase_entry
from src.ingestion.services.tokenization import count_tokens


@dataclass(frozen=True, slots=True, repr=False, kw_only=True)
class EmbeddingWork[Context]:
    source_type: SourceType
    chunk_id: int
    generation_id: int
    chunk_index: int
    source_id: int
    upstream_id: int
    ingested_at: datetime
    version: datetime | None
    context: Context
    section: str | None
    content: str
    tokens: int | None


async def lock_chunk_embedding(
    session: AsyncSession, chunk_id: int, configuration: EmbeddingConfiguration
) -> ChunkEmbedding | None:
    return await session.get(
        ChunkEmbedding, (chunk_id, configuration.id), with_for_update=True
    )


def has_valid_embedding(
    existing: ChunkEmbedding | None, configuration: EmbeddingConfiguration
) -> bool:
    if existing is None:
        return False
    try:
        validate_vector(existing.embedding, configuration.dimensions)
    except ValueError:
        return False
    return True


def checked_embedding_input(
    rules: ChunkRules,
    configuration: EmbeddingConfiguration,
    *,
    section: str | None,
    content: str,
    tokens: int | None,
) -> str | None:
    # Chunk 301 must still cost its recorded 42 tokens, including the prefix.
    if not content.strip():
        return None
    text = rules.build_input(section=section, content=content)
    actual = count_tokens(text, encoding=configuration.encoding)
    if actual != tokens or actual > configuration.max_input_tokens:
        return None
    return text


async def embed_batches[
    Context
](
    session_factory: SessionFactory,
    *,
    job_id: int,
    configuration: EmbeddingConfiguration,
    pending: list[tuple[EmbeddingWork[Context], str]],
    size: int,
    embed_batch: EmbedBatch,
) -> AsyncIterator[tuple[list[EmbeddingWork[Context]], list[list[float]] | None]]:
    if not pending:
        return
    source_type = pending[0][0].source_type
    if any(work.source_type != source_type for work, _ in pending):
        raise ValueError("Mixed embedding resources")
    # Cancellation before dispatch stops the whole window. Once sent,
    # collect both batches even if the second request finishes first.
    await check_phase_entry(
        session_factory,
        job_id=job_id,
        phase=IngestionPhase.EMBED,
        source_type=source_type,
    )
    batches = list(batched(pending, size))
    results = await asyncio.gather(
        *(
            _request_vectors(
                embed_batch, [text for _, text in batch], configuration.dimensions
            )
            for batch in batches
        ),
        return_exceptions=True,
    )
    # Request-local indices never cross batches, even if batch 2 finished first.
    for batch, vectors in zip(batches, results, strict=True):
        if isinstance(vectors, BaseException):
            raise vectors
        yield [work for work, _ in batch], vectors
    pr(
        {"job_id": job_id, "chunks": len(pending), "batches": len(batches)},
        "Ingestion.embed_batches",
    )


async def _request_vectors(
    embed_batch: EmbedBatch, texts: list[str], dimensions: int
) -> list[list[float]] | None:
    try:
        results = await embed_batch(texts)
    except (TimeoutError, EmbeddingResponseError):
        return None
    if not isinstance(results, list) or len(results) != len(texts):
        return None
    ordered: dict[int, list[float]] = {}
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
