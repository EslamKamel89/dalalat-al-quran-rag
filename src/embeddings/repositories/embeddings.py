from array import array
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel


@dataclass(frozen=True, slots=True)
class EmbeddingConfiguration:
    id: int
    provider: str
    model_name: str
    dimensions: int
    version: str
    encoding: str
    max_input_tokens: int
    input_format_version: str


async def resolve_embedding_configuration(
    session: AsyncSession,
    *,
    selector: str | None = None,
    model_id: int | None = None,
) -> EmbeddingConfiguration:
    """Resolve a selector or recover by ID without initializing a provider."""
    if (selector is None) == (model_id is None):
        raise ValueError("Specify one embedding selector or pinned ID")
    if selector is not None and not selector.strip():
        raise ValueError("Empty embedding selector")

    # selector="openai-large-v1" may resolve to row 2. Recovery uses model_id=2
    # even when a later job's selector points at row 3.
    criterion = (
        col(EmbeddingModel.id) == model_id
        if model_id is not None
        else col(EmbeddingModel.configuration_key) == selector
    )
    statement = (
        select(EmbeddingModel)
        .where(criterion)
        .execution_options(populate_existing=True)
    )
    model = (await session.exec(statement)).one_or_none()
    if model is None or model.id is None:
        raise LookupError("Embedding configuration does not exist")

    data = model.configuration
    if (
        model.provider != "openai"
        or model.model_name != "text-embedding-3-large"
        or model.dimensions != 3072
        or not model.version.strip()
        or not isinstance(data, dict)
        or set(data) != {"encoding", "max_input_tokens", "input_format_version"}
        or data["encoding"] != "cl100k_base"
        or data["input_format_version"] != "v1"
        or type(data["max_input_tokens"]) is not int
        or not 1 <= data["max_input_tokens"] <= 8192
    ):
        raise ValueError("Unsupported embedding configuration")
    return EmbeddingConfiguration(
        id=model.id,
        provider=model.provider,
        model_name=model.model_name,
        dimensions=model.dimensions,
        version=model.version,
        encoding=data["encoding"],
        max_input_tokens=data["max_input_tokens"],
        input_format_version=data["input_format_version"],
    )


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
    rows = (await session.exec(statement)).all()
    return [(chunk_id, float(score)) for chunk_id, score in rows]
