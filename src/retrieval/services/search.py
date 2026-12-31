"""Stateless question embedding and resource-specific lookup."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.articles.routes.citations import citation_urls
from src.core.config.settings import Settings
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.clients.embeddings import EmbeddingInputTooLong, embedding_phase
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    resolve_embedding_configuration,
)
from src.retrieval.repositories.candidates import Candidate, find_article_candidates
from src.retrieval.services.selection import Evidence, SelectionLimits, select_passages

MAX_QUESTION_CHARS = 8192


class InvalidQuestion(ValueError):
    """The submitted text cannot be searched."""


@dataclass(frozen=True, slots=True)
class QuestionVector:
    embedding: EmbeddingConfiguration
    vector: list[float]


@dataclass(frozen=True, slots=True)
class ResourceSearch:
    source_type: SourceType
    find_candidates: Callable[
        [AsyncSession, EmbeddingConfiguration, list[float], int],
        Awaitable[list[Candidate]],
    ]
    chunk_url: Callable[[Candidate], str]
    candidate_limit: int
    selection: SelectionLimits
    version: str = "v1"


def article_search(settings: Settings) -> ResourceSearch:
    def chunk_url(row: Candidate) -> str:
        # Article 17 uses IOQS 64 in its public link.
        return citation_urls(
            settings,
            upstream_id=row.upstream_id,
            generation_id=row.generation_id,
            chunk_id=row.chunk_id,
        ).chunk_url

    return ResourceSearch(
        source_type=SourceType.ARTICLE,
        find_candidates=find_article_candidates,
        chunk_url=chunk_url,
        candidate_limit=settings.retrieval_candidate_limit,
        selection=SelectionLimits(
            top_n_chunks=settings.retrieval_top_n_chunks,
            per_source=settings.retrieval_per_article,
            token_budget=settings.retrieval_token_budget,
            min_similarity=settings.retrieval_min_similarity,
        ),
    )


async def embed_question(
    question: str, *, settings: Settings, sessions: SessionFactory
) -> QuestionVector:
    # 1. Reject unbounded work before opening a client. The adapter also checks
    # the resolved model's token limit before sending anything to the provider.
    if not isinstance(question, str) or len(question) > MAX_QUESTION_CHARS:
        raise InvalidQuestion("Invalid question")
    question = question.strip()
    if not question or "\x00" in question:
        raise InvalidQuestion("Invalid question")
    async with sessions() as db:
        model = await resolve_embedding_configuration(
            db, selector=settings.active_embedding_model
        )
    # 2. "  ما الفرق بين منه وفيه؟  " becomes one plain input, without an article title.
    async with embedding_phase(settings, model) as embed:
        try:
            [result] = await embed([question])
        except EmbeddingInputTooLong:
            raise InvalidQuestion("Question exceeds the model limit") from None

    return QuestionVector(model, result.vector)


async def search_candidates(
    query: QuestionVector, resource: ResourceSearch, sessions: SessionFactory
) -> list[Candidate]:
    # Each lookup gets a fresh transaction. A failed statement cannot poison the next search.
    async with sessions() as db:
        rows = await resource.find_candidates(
            db, query.embedding, query.vector, resource.candidate_limit
        )
    if any(row.source_type != resource.source_type for row in rows):
        raise ValueError("Unexpected candidate resource")
    return rows


async def search_resource(
    query: QuestionVector, resource: ResourceSearch, sessions: SessionFactory
) -> list[Evidence]:
    candidates = await search_candidates(query, resource, sessions)
    selected = select_passages(candidates, resource.selection)
    # Chunk 91 at distance 0.6 gets score 0.82. Ranking restarts at 1 per resource.
    return [
        Evidence(
            rank=rank,
            score=row.cosine_similarity,
            distance=row.distance,
            source_type=row.source_type,
            source_id=row.source_id,
            upstream_id=row.upstream_id,
            title=row.title,
            generation_id=row.generation_id,
            chunk_id=row.chunk_id,
            chunk_index=row.chunk_index,
            chunk_text=row.chunk_text,
            section=row.section,
            start_offset=row.start_offset,
            end_offset=row.end_offset,
            token_count=row.token_count,
            embedding=query.embedding,
            retrieval_version=resource.version,
            chunk_url=resource.chunk_url(row),
            metadata=row.metadata,
        )
        for rank, row in enumerate(selected, 1)
    ]
