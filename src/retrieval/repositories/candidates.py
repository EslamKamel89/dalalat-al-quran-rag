"""Retrieve compatible passages from live article generations."""

from dataclasses import dataclass, field

from sqlalchemy import Float
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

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


@dataclass(frozen=True, slots=True, kw_only=True)
class Candidate:
    source_id: int
    upstream_id: int
    title: str
    generation_id: int
    chunk_id: int
    chunk_index: int
    chunk_text: str
    section: str | None
    start_offset: int | None
    end_offset: int | None
    token_count: int | None
    distance: float
    source_type: SourceType
    metadata: dict[str, str | int | None] = field(default_factory=dict)

    @property
    def cosine_similarity(self) -> float:
        return cosine_similarity(self.distance)


async def find_article_candidates(
    db: AsyncSession,
    model: EmbeddingConfiguration,
    query: list[float],
    limit: int,
) -> list[Candidate]:
    vector = validate_vector(query, model.dimensions)
    # pgvector's <-> operator returns L2 distance, e.g. 0.25 for chunk 90.
    distance = (
        col(ChunkEmbedding.embedding)
        .op("<->", return_type=Float)(vector)
        .label("distance")
    )

    # 1. Follow each vector to its chunk, generation and owning article.
    statement = (
        select(DocumentChunk, Article.upstream_id, Article.name, distance)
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
    candidates: list[Candidate] = []
    for chunk, upstream_id, title, l2 in await db.exec(statement):
        if chunk.id is None:
            raise RuntimeError("Missing persisted chunk ID")
        # The ownership checks above pair chunk.source_id=17 with upstream_id=64.
        candidates.append(
            Candidate(
                source_type=chunk.source_type,
                source_id=chunk.source_id,
                upstream_id=upstream_id,
                title=title,
                generation_id=chunk.generation_id,
                chunk_id=chunk.id,
                chunk_index=chunk.chunk_index,
                chunk_text=chunk.content,
                section=chunk.section,
                start_offset=chunk.start_offset,
                end_offset=chunk.end_offset,
                token_count=chunk.token_count,
                distance=l2,
            )
        )
    return candidates
