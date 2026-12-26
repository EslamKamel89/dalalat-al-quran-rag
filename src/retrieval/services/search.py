"""Stateless question embedding and article candidate lookup."""

from dataclasses import dataclass

from src.core.config.settings import Settings
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.clients.embeddings import EmbeddingInputTooLong, embedding_phase
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    resolve_embedding_configuration,
)
from src.retrieval.repositories.candidates import (
    ArticleCandidate,
    find_article_candidates,
)
from src.retrieval.services.selection import SelectionLimits, select_passages

MAX_QUESTION_CHARS = 8192


class InvalidQuestion(ValueError):
    """The submitted text cannot be searched."""


@dataclass(frozen=True, slots=True)
class RetrievalConfig:
    embedding: EmbeddingConfiguration
    candidate_limit: int
    selection: SelectionLimits
    version: str = "v1"


async def search_candidates(
    question: str,
    *,
    settings: Settings,
    sessions: SessionFactory,
) -> tuple[RetrievalConfig, list[ArticleCandidate]]:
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
    # Snapshot the same limits for both stages. Of 24 candidates, keep up to
    # 8 passages, including at most 3 from article 64.
    config = RetrievalConfig(
        embedding=model,
        candidate_limit=settings.retrieval_candidate_limit,
        selection=SelectionLimits(
            top_n_chunks=settings.retrieval_top_n_chunks,
            per_article=settings.retrieval_per_article,
            token_budget=settings.retrieval_token_budget,
            min_similarity=settings.retrieval_min_similarity,
        ),
    )

    # 2. "  ما الفرق بين منه وفيه؟  " becomes one plain input, without an article title.
    async with embedding_phase(settings, config.embedding) as embed:
        try:
            [result] = await embed([question])
        except EmbeddingInputTooLong:
            raise InvalidQuestion("Question exceeds the model limit") from None

    # 3. Model 2 produced result.vector, so only model 2 can supply candidates.
    # Provider failures propagate. An empty list means the query found no rows.
    async with sessions() as db:
        candidates = await find_article_candidates(
            db,
            model=config.embedding,
            query=result.vector,
            limit=config.candidate_limit,
        )
    return config, candidates


async def search_articles(
    question: str,
    *,
    settings: Settings,
    sessions: SessionFactory,
) -> tuple[RetrievalConfig, list[ArticleCandidate]]:
    """Return whole passages in rank order with the limits used for this question."""
    config, candidates = await search_candidates(
        question, settings=settings, sessions=sessions
    )
    return config, select_passages(candidates, config.selection)
