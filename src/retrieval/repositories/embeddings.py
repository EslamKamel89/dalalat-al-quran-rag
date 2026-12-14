from array import array
from collections.abc import Sequence
from math import isfinite

from sqlalchemy import select
from sqlmodel import col
from sqlmodel.ext.asyncio.session import AsyncSession

from src.retrieval.models.embeddings import ChunkEmbedding, EmbeddingModel


def validate_vector(values: Sequence[float], dimensions: int) -> list[float]:
    if len(values) != dimensions:
        raise ValueError(f"Expected a vector with {dimensions} dimensions")
    vector = array("f", values)
    if not all(isfinite(val) for val in vector):
        raise ValueError("Vector elements must be finite at float32 precision")
    return vector.tolist()


async def add_chunk_embedding(
    session: AsyncSession,
    *,
    chunk_id: int,
    embedding_model_id: int,
    values: Sequence[float],
) -> ChunkEmbedding:
    model = await session.get(EmbeddingModel, embedding_model_id)
    if model is None:
        raise LookupError("Embedding configuration does not exist")
    row = ChunkEmbedding(
        chunk_id=chunk_id,
        embedding_model_id=embedding_model_id,
        embedding=validate_vector(values, model.dimensions),
    )
    session.add(row)
    await session.flush()
    return row


async def find_nearest_embeddings(
    session: AsyncSession,
    *,
    embedding_model_id: int,
    query: Sequence[float],
    limit: int,
) -> list[tuple[int, float]]:
    """

    The method runs two queries. First, `session.get()` loads the model configuration if it’s not already cached in the session:

    ```sql
    SELECT id, provider, model_name, dimensions, version, configuration
    FROM embedding_models
    WHERE id = :embedding_model_id;
    ```

    Python then validates the query vector against the model’s `dimensions`. The full search query is:

    ```sql
    WITH compatible_embeddings AS MATERIALIZED (
        SELECT chunk_id, embedding
        FROM chunk_embeddings
        WHERE embedding_model_id = :embedding_model_id
    )
    SELECT
        chunk_id,
        embedding <-> :query_vector AS distance
    FROM compatible_embeddings
    ORDER BY distance ASC, chunk_id ASC
    LIMIT :limit;
    ```

    `<->` is pgvector’s L2 distance operator. The `:name` placeholders represent parameters bound by SQLAlchemy.
    """

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    model = await session.get(EmbeddingModel, embedding_model_id)
    if model is None:
        raise LookupError("Embedding configuration does not exist")
    query_vector = validate_vector(query, model.dimensions)
    compatible = (
        select(col(ChunkEmbedding.chunk_id), col(ChunkEmbedding.embedding))
        .where(col(ChunkEmbedding.embedding_model_id) == embedding_model_id)
        .cte("compatible_embeddings")
        .prefix_with("MATERIALIZED", dialect="postgresql")
    )
    distance = compatible.c.embedding.l2_distance(query_vector).label("distance")
    statement = (
        select(compatible.c.chunk_id, distance)
        .order_by(distance, compatible.c.chunk_id)
        .limit(limit)
    )
    rows = (await session.execute(statement)).all()
    return [(chunk_id, float(score)) for chunk_id, score in rows]
