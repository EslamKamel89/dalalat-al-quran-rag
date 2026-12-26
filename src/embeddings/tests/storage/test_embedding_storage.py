import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select

from src.articles.models.storage import (
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.core.persistence.database import create_database_engine, create_session_factory
from src.core.tests.persistence.postgres import postgres_settings  # noqa: F401
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel
from src.embeddings.repositories.embeddings import (
    add_chunk_embedding,
    find_nearest_embeddings,
)


def test_registry_uniqueness_and_mixed_dimension_search(postgres_settings) -> None:
    async def verify():
        engine = create_database_engine(postgres_settings)
        sessions = create_session_factory(engine)
        try:
            async with sessions.begin() as session:
                legacy = {
                    "input_format_version": "1",
                    "document_input": "plain_chunk_text",
                    "query_input": "plain_query_text",
                }
                seed = (
                    await session.exec(
                        select(EmbeddingModel).where(
                            col(EmbeddingModel.configuration_key).is_(None),
                            col(EmbeddingModel.configuration) == legacy,
                            col(EmbeddingModel.version) == "1",
                            col(EmbeddingModel.dimensions) == 3072,
                            col(EmbeddingModel.provider) == "openai",
                            col(EmbeddingModel.model_name) == "text-embedding-3-large",
                        )
                    )
                ).one()
                assert seed.dimensions == 3072
                assert seed.configuration == legacy
                with pytest.raises(
                    IntegrityError, match="uq_embedding_models_configuration"
                ):
                    async with session.begin_nested():
                        session.add(
                            EmbeddingModel(
                                provider=seed.provider,
                                model_name=seed.model_name,
                                dimensions=seed.dimensions,
                                version=seed.version,
                                configuration=dict(
                                    reversed(list(seed.configuration.items()))
                                ),
                            )
                        )
                        await session.flush()

                alternate = EmbeddingModel(
                    provider="fixture",
                    model_name="three",
                    dimensions=3,
                    version="1",
                    configuration={},
                )
                generation = DocumentGeneration(
                    source_type=SourceType.ARTICLE,
                    source_id=100,
                    created_at=datetime.now(UTC),
                    status=DocumentGenerationStatus.BUILDING,
                    expected_chunk_count=3,
                    persisted_chunk_count=3,
                )
                session.add_all([alternate, generation])
                await session.flush()
                chunks = [
                    DocumentChunk(
                        generation_id=generation.id,
                        source_type=SourceType.ARTICLE,
                        source_id=generation.source_id,
                        chunk_index=i,
                        content=f"passage {i}",
                    )
                    for i in range(3)
                ]
                session.add_all(chunks)
                await session.flush()

                near = [1.0] + [0.0] * 3071
                far = [3.0] + [0.0] * 3071
                for chunk, vector in zip(chunks[:2], (far, near), strict=True):
                    await add_chunk_embedding(
                        session,
                        chunk_id=chunk.id,
                        embedding_model_id=seed.id,
                        values=vector,
                    )
                for chunk in chunks[1:]:
                    await add_chunk_embedding(
                        session,
                        chunk_id=chunk.id,
                        embedding_model_id=alternate.id,
                        values=[1.0, 0.0, 0.0],
                    )
                with pytest.raises(ValueError, match="3072"):
                    await add_chunk_embedding(
                        session,
                        chunk_id=chunks[2].id,
                        embedding_model_id=seed.id,
                        values=[1.0, 0.0, 0.0],
                    )

            async with sessions() as session:
                first, shared, alternate_only = (chunk.id for chunk in chunks)
                original = await session.get(ChunkEmbedding, (shared, seed.id))
                secondary = await session.get(ChunkEmbedding, (shared, alternate.id))
                assert len(original.embedding) == 3072
                assert len(secondary.embedding) == 3
                assert await find_nearest_embeddings(
                    session,
                    embedding_model_id=seed.id,
                    query=near,
                    limit=10,
                ) == [(shared, 0.0), (first, 2.0)]
                assert await find_nearest_embeddings(
                    session,
                    embedding_model_id=alternate.id,
                    query=[1.0, 0.0, 0.0],
                    limit=10,
                ) == [(shared, 0.0), (alternate_only, 0.0)]
                with pytest.raises(ValueError, match="3072"):
                    await find_nearest_embeddings(
                        session,
                        embedding_model_id=seed.id,
                        query=[1.0],
                        limit=1,
                    )
        finally:
            await engine.dispose()

    asyncio.run(verify())
