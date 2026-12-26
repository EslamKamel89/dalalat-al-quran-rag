import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.repositories.articles import get_article_by_upstream_id
from src.articles.repositories.generations import get_generation_chunks
from src.core.persistence.database import create_database_engine, create_session_factory
from src.core.tests.persistence.postgres import postgres_settings  # noqa: F401


def test_article_round_trip_and_generation_history(postgres_settings) -> None:
    async def verify():
        engine = create_database_engine(postgres_settings)
        sessions = create_session_factory(engine)
        version = datetime(2026, 12, 13, 12, 30, 5, 123456, tzinfo=UTC)
        try:
            async with sessions.begin() as session:
                article = Article(
                    upstream_id=2**32,
                    name="مقال",
                    description='<p style="color:red">نص</p>',
                    cleaned_html="<p>نص</p>",
                    updated_at=version,
                    last_ingestion_time=version,
                    enabled=False,
                    seq=1,
                    series=2,
                    parent=3,
                    indexing_status=ArticleIndexingStatus.INDEXED,
                )
                session.add(article)
                await session.flush()
                for status in (
                    DocumentGenerationStatus.RETIRED,
                    DocumentGenerationStatus.COMPLETE,
                ):
                    generation = DocumentGeneration(
                        source_type=SourceType.ARTICLE,
                        source_id=article.id,
                        source_version_at=version,
                        status=status,
                        expected_chunk_count=2,
                        persisted_chunk_count=2,
                        created_at=version,
                        completed_at=version,
                    )
                    session.add(generation)
                    await session.flush()
                    if status == DocumentGenerationStatus.RETIRED:
                        historical_id = generation.id
                    else:
                        article.active_generation_id = generation.id
                        for index in (1, 0):
                            session.add(
                                DocumentChunk(
                                    generation_id=generation.id,
                                    source_type=SourceType.ARTICLE,
                                    source_id=article.id,
                                    source_version_at=version,
                                    chunk_index=index,
                                    content=f"نص {index}",
                                )
                            )

            async with sessions() as session:
                stored = await get_article_by_upstream_id(session, 2**32)
                assert stored is not None
                assert stored.id != stored.upstream_id
                assert stored.description == article.description
                assert stored.cleaned_html == article.cleaned_html
                assert stored.updated_at == version
                assert (stored.enabled, stored.seq, stored.series, stored.parent) == (
                    False,
                    1,
                    2,
                    3,
                )
                query = select(Article).options(selectinload(Article.active_generation))
                loaded = (
                    await session.exec(query.where(Article.id == stored.id))
                ).one()
                assert (
                    loaded.active_generation.status == DocumentGenerationStatus.COMPLETE
                )
                chunks = await get_generation_chunks(
                    session, stored.active_generation_id
                )
                assert [chunk.content for chunk in chunks] == ["نص 0", "نص 1"]
                assert all(chunk.source_version_at == version for chunk in chunks)
                history = await session.get(DocumentGeneration, historical_id)
                assert history.status == DocumentGenerationStatus.RETIRED
                assert history.source_version_at == version
                assert await get_generation_chunks(session, historical_id) == []

                with pytest.raises(IntegrityError, match="uq_articles_upstream_id"):
                    async with session.begin_nested():
                        session.add(
                            Article(
                                upstream_id=stored.upstream_id,
                                name="Duplicate",
                                last_ingestion_time=version,
                                indexing_status=ArticleIndexingStatus.PENDING,
                            )
                        )
                        await session.flush()
        finally:
            await engine.dispose()

    asyncio.run(verify())
