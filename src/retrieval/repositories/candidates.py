"""Retrieve compatible passages from live article generations."""

from dataclasses import dataclass

from sqlalchemy import Float
from sqlmodel import col
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.embeddings.models.embeddings import ChunkEmbedding
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    validate_vector,
)


def cosine_similarity(distance: float) -> float:
    """Convert L2 distance between unit-length OpenAI embeddings to cosine similarity."""
    # distance=0.6 gives 0.82. Keep full precision until display.
    return 1 - distance**2 / 2


@dataclass(frozen=True, slots=True)
class ArticleCandidate:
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
    distance: float

    @property
    def cosine_similarity(self) -> float:
        return cosine_similarity(self.distance)


async def find_article_candidates(
    db: AsyncSession,
    *,
    model: EmbeddingConfiguration,
    query: list[float],
    limit: int,
) -> list[ArticleCandidate]:
    vector = validate_vector(query, model.dimensions)
    # pgvector's <-> operator returns L2 distance, e.g. 0.25 for chunk 90.
    distance = (
        col(ChunkEmbedding.embedding)
        .op("<->", return_type=Float)(vector)
        .label("distance")
    )

    # 1. Follow each vector to its chunk, generation and owning article.
    statement = (
        Select[
            int,
            int,
            str,
            int,
            int,
            int,
            str,
            str | None,
            int | None,
            int | None,
            int | None,
            float,
        ](
            col(Article.id),
            col(Article.upstream_id),
            col(Article.name),
            col(DocumentChunk.generation_id),
            col(DocumentChunk.id),
            col(DocumentChunk.chunk_index),
            col(DocumentChunk.content),
            col(DocumentChunk.section),
            col(DocumentChunk.start_offset),
            col(DocumentChunk.end_offset),
            col(DocumentChunk.token_count),
            distance,
        )
        .select_from(ChunkEmbedding)
        .join(DocumentChunk, col(DocumentChunk.id) == ChunkEmbedding.chunk_id)
        .join(
            DocumentGeneration,
            col(DocumentGeneration.id) == DocumentChunk.generation_id,
        )
        .join(Article, col(Article.id) == DocumentGeneration.source_id)
        # 2. A closer chunk from retired build 72 cannot displace active build 73.
        .where(
            col(ChunkEmbedding.embedding_model_id) == model.id,
            col(DocumentGeneration.embedding_model_id) == model.id,
            col(DocumentGeneration.source_type) == SourceType.ARTICLE,
            col(DocumentChunk.source_type) == SourceType.ARTICLE,
            col(DocumentChunk.source_id) == Article.id,
            col(Article.deleted_at).is_(None),
            col(Article.active_generation_id) == DocumentGeneration.id,
            col(DocumentGeneration.status) == DocumentGenerationStatus.COMPLETE,
        )
        # 3. At distance 0.25, chunk 90 precedes 91 even when limit=1.
        .order_by(distance, col(DocumentChunk.id))
        .limit(limit)
    )
    result = await db.exec(statement)
    return [ArticleCandidate(*row) for row in result]
