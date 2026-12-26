import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
)
from src.articles.seeders import demo
from src.articles.tests.ingestion.ioqs import pages, record
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionPhase,
)
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel


def test_production_refused(monkeypatch):
    monkeypatch.setattr(
        demo, "create_database_engine", lambda _: pytest.fail("database opened")
    )
    with pytest.raises(RuntimeError, match="development"):
        asyncio.run(demo.seed_demo(Settings(_env_file=None, environment="production")))


@pytest.fixture
def demo_settings(postgres_settings, monkeypatch):
    from src.ingestion.services import publication
    from src.embeddings.clients import embeddings

    publish = AsyncMock()
    embed = AsyncMock()
    monkeypatch.setattr(publication, "dispatch_article_ingestion", publish)
    monkeypatch.setattr(embeddings, "embedding_phase", embed)
    html = "".join(f"<h2>قسم {i}</h2><p>نص تجريبي</p>" for i in range(4))
    (response,) = pages([record(17), record(18, description=html)])

    async def send(self, request, **kwargs):
        assert request.method == "GET" and request.url.host == "ioqs.org"
        return httpx.Response(200, json=response, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    yield postgres_settings.model_copy(
        update={
            "environment": "development",
            "ioqs_page_size": 2,
            "pr_debug": False,
        }
    ), html
    publish.assert_not_called()
    embed.assert_not_called()


def test_connected_seed_and_conflict(database, demo_settings):
    run, sessions = database
    settings, html = demo_settings

    async def verify():
        async with sessions.begin() as session:
            unrelated = Article(
                upstream_id=99,
                name="Existing",
                last_ingestion_time=datetime.now(UTC),
                indexing_status=ArticleIndexingStatus.PENDING,
            )
            session.add(unrelated)
            await session.flush()
            before = unrelated.model_dump()
            models = (await session.exec(select(EmbeddingModel.id))).all()
        await demo.seed_demo(settings)
        with pytest.raises(ValueError, match="already exists"):
            await demo.seed_demo(settings)
        async with sessions() as session:
            existing, article = (
                await session.exec(select(Article).order_by(Article.id))
            ).all()
            assert existing.model_dump() == before
            assert article.upstream_id == 18 and article.description == html
            assert (
                article.cleaned_html
                and article.indexing_status == ArticleIndexingStatus.INDEXED
            )
            failed_job, job = (
                await session.exec(select(IngestionJob).order_by(IngestionJob.id))
            ).all()
            failure, item = (
                await session.exec(
                    select(IngestionJobItem).order_by(IngestionJobItem.job_id)
                )
            ).all()
            failed, generation = (
                await session.exec(
                    select(DocumentGeneration).order_by(DocumentGeneration.id)
                )
            ).all()
            assert (
                failed.status == DocumentGenerationStatus.FAILED
                and failed.completed_at is None
            )
            assert (
                failed.source_id == article.id
                and failed.embedding_model_id == job.embedding_model_id
            )
            assert failed_job.status == IngestionJobStatus.FAILED
            assert (
                failed_job.started_at
                <= failed.created_at
                <= failed_job.finished_at
                <= job.started_at
            )
            assert failure.job_id == failed_job.id and failure.source_id == article.id
            assert failure.failed and failure.failed_phase == IngestionPhase.EMBED
            assert (
                failure.action == demo.MirrorAction.INSERT
                and item.action == demo.MirrorAction.UNCHANGED
            )
            assert item.job_id == job.id and item.upstream_id == 18 and not item.failed
            assert item.source_id == generation.source_id == article.id
            assert job.status == IngestionJobStatus.COMPLETED and job.attempts == 1
            assert job.started_at <= generation.created_at <= job.finished_at
            assert job.finished_at == generation.completed_at
            assert generation.status == DocumentGenerationStatus.COMPLETE
            assert generation.id == article.active_generation_id
            assert generation.embedding_model_id == job.embedding_model_id
            assert set((await session.exec(select(EmbeddingModel.id))).all()) == set(
                models
            )
            model = await session.get(EmbeddingModel, job.embedding_model_id)
            assert model.configuration_key == settings.active_embedding_model
            chunks = await demo.get_generation_chunks(session, generation.id)
            older = await demo.get_generation_chunks(session, failed.id)
            assert (
                failed.persisted_chunk_count
                == failed.expected_chunk_count
                == len(older)
            )
            assert [row.content for row in older] == [row.content for row in chunks]
            for row in older:
                vector = await session.get(ChunkEmbedding, (row.id, model.id))
                assert (vector is None) == (row.id == older[-1].id)
            assert (
                generation.persisted_chunk_count
                == generation.expected_chunk_count
                == len(chunks)
            )
            assert 3 <= len(chunks) <= 5
            for i, chunk in enumerate(chunks):
                assert (
                    chunk.generation_id == generation.id
                    and chunk.source_id == article.id
                )
                assert chunk.chunk_index == i and chunk.token_count > 0
                vector = await session.get(ChunkEmbedding, (chunk.id, model.id))
                assert len(vector.embedding) == model.dimensions
                assert (
                    vector.embedding[i] == 1
                    and sum(abs(x) for x in vector.embedding) == 1
                )

    run(verify())


def test_seed_rollback(database, demo_settings, monkeypatch):
    run, sessions = database
    settings, _ = demo_settings
    store = demo.add_chunk_embedding

    async def interrupt(*args, **kwargs):
        await store(*args, **kwargs)
        # Fail during the second build to verify rollback includes the first job.
        if (await args[0].exec(select(IngestionJob))).first() is not None:
            raise RuntimeError("after vector flush")

    async def verify():
        monkeypatch.setattr(demo, "add_chunk_embedding", interrupt)
        with pytest.raises(RuntimeError, match="after vector flush"):
            await demo.seed_demo(settings)
        async with sessions() as session:
            for table in (
                Article,
                DocumentGeneration,
                DocumentChunk,
                ChunkEmbedding,
                IngestionJob,
                IngestionJobItem,
            ):
                assert not (await session.exec(select(table))).all()

    run(verify())


@pytest.mark.parametrize("available", [True, False])
def test_bounded_selection(database, demo_settings, monkeypatch, available):
    run, sessions = database
    settings, _ = demo_settings
    records = [record(i, description=None) for i in range(17, 25)]
    if available:
        records[4] = record(21)
    responses = pages(records)
    requested = []

    async def send(self, request, **kwargs):
        number = int(request.url.path.split("/")[-1])
        requested.append(number)
        return httpx.Response(200, json=responses[number - 1], request=request)

    async def verify():
        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        if available:
            await demo.seed_demo(settings)
        else:
            with pytest.raises(ValueError, match="No indexable article"):
                await demo.seed_demo(settings)
        assert requested == [1, 2, 3]
        async with sessions() as session:
            ids = (await session.exec(select(Article.upstream_id))).all()
            assert ids == ([21] if available else [])

    run(verify())


@pytest.mark.parametrize("queued", [True, False])
def test_demo_refuses_active_ingestion(database, demo_settings, queued):
    from src.ingestion.models.jobs import IngestionMode
    from src.ingestion.repositories.jobs import ArticleIngestionBusyError
    from src.ingestion.services.jobs import start_ingestion_job

    run, sessions = database
    settings, _ = demo_settings

    async def verify():
        job_id = await start_ingestion_job(
            sessions,
            mode=IngestionMode.FULL,
            initial_phase=IngestionPhase.SYNCHRONIZE,
            page_size=2,
            queue_only=queued,
        )
        with pytest.raises(ArticleIngestionBusyError):
            await demo.seed_demo(settings)
        async with sessions() as session:
            (job,) = (await session.exec(select(IngestionJob))).all()
            assert job.id == job_id
            assert job.status == (
                IngestionJobStatus.QUEUED if queued else IngestionJobStatus.RUNNING
            )
            for table in (
                Article,
                IngestionJobItem,
                DocumentGeneration,
                DocumentChunk,
                ChunkEmbedding,
            ):
                assert not (await session.exec(select(table))).all()

    run(verify())
