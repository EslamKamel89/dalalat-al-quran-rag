"""Shared evidence and history boundary for one validated question."""

from typing import Literal

from pydantic import BaseModel, FiniteFloat

from src.articles.routes.citations import citation_urls
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.retrieval.models.history import RetrievalRecord, SavedMatch
from src.retrieval.services.search import InvalidQuestion, search_articles

Channel = Literal["api", "public", "mcp"]


class ArticleEvidence(BaseModel):
    rank: int
    score: FiniteFloat
    metric: Literal["cosine_similarity"] = "cosine_similarity"
    distance: FiniteFloat
    distance_metric: Literal["l2"] = "l2"
    article_id: int
    upstream_id: int
    title: str
    generation_id: int
    chunk_id: int
    chunk_index: int
    content: str
    section: str | None
    start_offset: int | None
    end_offset: int | None
    token_count: int | None
    embedding: EmbeddingConfiguration
    retrieval_version: str
    article_url: str
    chunk_url: str


async def retrieve_articles(
    question: str,
    *,
    channel: Channel,
    settings: Settings,
    sessions: SessionFactory,
) -> list[ArticleEvidence]:
    try:
        # 1. Preserve selection order. Chunk 91 at distance 0.6 gets score 0.82.
        config, rows = await search_articles(
            question, settings=settings, sessions=sessions
        )
        results: list[ArticleEvidence] = []
        for rank, row in enumerate(rows, start=1):
            # 2. Local article 17 uses IOQS 64 in both public links.
            links = citation_urls(
                settings,
                upstream_id=row.upstream_id,
                generation_id=row.generation_id,
                chunk_id=row.chunk_id,
            )
            results.append(
                ArticleEvidence(
                    rank=rank,
                    score=row.cosine_similarity,
                    distance=row.distance,
                    article_id=row.article_id,
                    upstream_id=row.upstream_id,
                    title=row.title,
                    generation_id=row.generation_id,
                    chunk_id=row.chunk_id,
                    chunk_index=row.chunk_index,
                    content=row.content,
                    section=row.section,
                    start_offset=row.start_offset,
                    end_offset=row.end_offset,
                    token_count=row.token_count,
                    embedding=config.embedding,
                    retrieval_version=config.version,
                    article_url=links.article_url,
                    chunk_url=links.chunk_url,
                )
            )
    except InvalidQuestion:
        raise
    except Exception:
        await record_history(sessions, channel, question, None)
        raise

    await record_history(sessions, channel, question, results)
    return results


async def record_history(
    sessions: SessionFactory,
    channel: Channel,
    question: str,
    results: list[ArticleEvidence] | None,
) -> None:
    # None means failure. An empty list means the search completed without matches.
    try:
        matches: list[SavedMatch] = []
        if results is None:
            outcome = "failed"
        else:
            outcome = "success" if results else "empty"
            # Rank 1 becomes matches[0]. No passage text or provider details are saved.
            matches = [
                SavedMatch(chunk_id=item.chunk_id, score=item.score) for item in results
            ]

        async with sessions.begin() as db:
            db.add(
                RetrievalRecord(
                    channel=channel,
                    question=question,
                    outcome=outcome,
                    matches=matches,
                )
            )
    except Exception:
        # Database exceptions can include the question in bound parameters.
        pr({"channel": channel, "status": "unavailable"}, "Retrieval.record_history")
