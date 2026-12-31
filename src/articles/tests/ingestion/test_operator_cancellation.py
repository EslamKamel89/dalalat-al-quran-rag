"""Exercise operator cancellation with real job locks and disposable storage."""

import asyncio

import pytest
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus as State,
    DocumentGeneration,
)
from src.articles.services import (
    chunk_processing,
    embedding,
    preparation,
    synchronization,
)
from src.articles.tests.ingestion.ioqs import client_for, pages, record
from src.articles.tests.ingestion.test_vector_storage import vector_run  # noqa: F401
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus as Status,
    IngestionMode as Mode,
    IngestionPhase as Phase,
)
from src.ingestion.services import embedding_configuration, ingestion
from src.ingestion.services import embedding as shared_embedding
from src.ingestion.services.job_control import request_job_cancellation
from src.ingestion.tests import helpers
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.clients.embeddings import EmbeddingResult
from src.embeddings.models.embeddings import ChunkEmbedding


async def cancel_running(sessions):
    async with sessions() as session:
        query = select(IngestionJob).where(IngestionJob.status == Status.RUNNING)
        job = (await session.exec(query)).one()
    assert await request_job_cancellation(sessions, job_id=job.id) == Status.RUNNING


async def cancelled_job(sessions, phase):
    async with sessions() as session:
        query = select(IngestionJob).where(IngestionJob.status == Status.CANCELLED)
        job = (await session.exec(query)).one()
        assert job.phase == phase and job.attempts == 1
        assert job.cancellation_requested_at is not None
        assert job.cancelled_at == job.finished_at and job.finished_at is not None
        return job


@pytest.mark.parametrize("standalone", [False, True])
@pytest.mark.parametrize("stop_page", [0, 1, 2])
def test_scan_boundaries(database, monkeypatch, standalone, stop_page):
    run, sessions = database
    settings = Settings(_env_file=None, ioqs_page_size=2)
    inventory = synchronization.get_article_inventory

    async def verify():
        # Article 99 must survive even when both pages arrived before cancellation.
        async with client_for(pages([record(99)])) as seed:
            await synchronization.scan_articles(sessions, seed)
        async with client_for(pages([record(i) for i in (17, 18, 19)])) as client:
            fetch = client.fetch_page
            calls = []

            async def load(session):
                snapshot = await inventory(session)
                if stop_page == 0:
                    await cancel_running(sessions)
                return snapshot

            async def page(*args, **kwargs):
                calls.append(await fetch(*args, **kwargs))
                if len(calls) == stop_page:
                    await cancel_running(sessions)
                return calls[-1]

            monkeypatch.setattr(synchronization, "get_article_inventory", load)
            monkeypatch.setattr(client, "fetch_page", page)
            monkeypatch.setattr(ingestion, "IOQSArticleClient", lambda **kwargs: client)
            if standalone:
                result = await synchronization.scan_articles(sessions, client)
                assert result.status == Status.CANCELLED
            else:
                await helpers.run_ingestion(sessions, settings=settings)

        job = await cancelled_job(sessions, Phase.SYNCHRONIZE)
        assert len(calls) == stop_page == job.next_page - 1
        assert not job.inventory_complete
        report = await synchronization.get_article_scan_result(sessions, job.id)
        assert report.observed == min(2 * stop_page, 3) and not report.missing
        async with sessions() as session:
            rows = (await session.exec(select(Article))).all()
            assert {a.upstream_id for a in rows} == {
                99,
                *range(17, 17 + report.observed),
            }
            assert all(a.indexing_status == State.PENDING for a in rows)

    run(verify())


@pytest.mark.parametrize("phase", [Phase.PREPARE, Phase.CHUNK])
def test_finish_current_article(database, monkeypatch, phase):
    run, sessions = database
    settings = Settings(_env_file=None, ioqs_page_size=2, indexing_batch_size=2)
    owner, name = {
        Phase.PREPARE: (preparation, "_persist_preparation"),
        Phase.CHUNK: (chunk_processing, "_persist_chunk_result"),
    }[phase]
    persist = getattr(owner, name)

    async def interrupt(*args, **kwargs):
        await cancel_running(sessions)
        return await persist(*args, **kwargs)

    async def verify():
        async with client_for(pages([record(17), record(18)])) as client:
            monkeypatch.setattr(ingestion, "IOQSArticleClient", lambda **kwargs: client)
            monkeypatch.setattr(owner, name, interrupt)
            await helpers.run_ingestion(sessions, settings=settings)
        job = await cancelled_job(sessions, phase)
        assert job.inventory_complete
        async with sessions() as session:
            rows = (await session.exec(select(Article).order_by(Article.id))).all()
            # Both candidates were selected together. Only the first advances.
            expected = (
                [State.CLEANED, State.PENDING]
                if phase == Phase.PREPARE
                else [State.CHUNKED, State.CLEANED]
            )
            assert [a.indexing_status for a in rows] == expected
            assert all(a.active_generation_id is None for a in rows)
            builds = (await session.exec(select(DocumentGeneration))).all()
            if phase == Phase.CHUNK:
                (build,) = builds
                assert build.expected_chunk_count == build.persisted_chunk_count == 1
            else:
                assert not builds

    run(verify())


@pytest.mark.parametrize("point", ["dispatch", "in_flight", "activation"])
@pytest.mark.parametrize("mode", [Mode.FULL, Mode.EMBED_ONLY])
def test_embedding_window(database, vector_run, monkeypatch, point, mode):
    run, sessions = database
    requests = []
    release = asyncio.Event()
    store = embedding.store_embedding_batch
    submitted = []

    async def capture(*args):
        submitted.append(args)
        await store(*args)

    monkeypatch.setattr(embedding, "store_embedding_batch", capture)

    async def embed(texts):
        requests.append(len(texts))
        if len(requests) == 1:
            await asyncio.wait_for(release.wait(), timeout=5)
        elif len(requests) == 2:
            if point == "in_flight":
                await cancel_running(sessions)
            release.set()
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify():
        if mode == Mode.EMBED_ONLY:
            await vector_run(sessions, None, Mode.CHUNK_ONLY, 6)
        if point != "in_flight":
            name = "check_phase_entry" if point == "dispatch" else "activate_generation"
            owner = shared_embedding if point == "dispatch" else embedding
            original = getattr(owner, name)

            async def interrupt(*args, **kwargs):
                await cancel_running(sessions)
                return await original(*args, **kwargs)

            monkeypatch.setattr(owner, name, interrupt)
        report = await vector_run(sessions, embed, mode, 6)
        assert report.status == Status.CANCELLED and not report.failed
        await cancelled_job(sessions, Phase.EMBED)
        assert requests == ([] if point == "dispatch" else [2, 2])
        async with sessions() as session:
            vectors = (await session.exec(select(ChunkEmbedding))).all()
            assert len(vectors) == sum(requests)
            assert all(
                a.active_generation_id is None
                for a in (await session.exec(select(Article))).all()
            )
        if submitted:
            # The exception for submitted work ends once the job is terminal.
            with pytest.raises(
                RuntimeError, match="Inactive or mismatched embedding job"
            ):
                await store(*submitted[0])
        if point == "in_flight":
            # The next job reuses four committed vectors and requests only the final two.
            resumed = await vector_run(sessions, embed)
            assert resumed.status == Status.COMPLETED and requests == [2, 2, 2]
            async with sessions() as session:
                assert all(
                    a.active_generation_id
                    for a in (await session.exec(select(Article))).all()
                )

    run(verify())


def test_cancel_between_local_reports(database, vector_run, monkeypatch):
    run, sessions = database
    query = embedding_configuration.get_incompatible_builds
    lock = embedding_configuration.get_ingestion_job
    cursors = []

    async def one_build(session, **kwargs):
        cursors.append(kwargs["after_id"])
        return await query(session, **{**kwargs, "limit": 1})

    async def before_lock(session, job_id):
        if cursors:
            await cancel_running(sessions)
        return await lock(session, job_id)

    async def verify():
        await vector_run(sessions, None, Mode.CHUNK_ONLY, 2)
        async with sessions.begin() as session:
            for build in (await session.exec(select(DocumentGeneration))).all():
                build.embedding_model_id = None
        monkeypatch.setattr(
            embedding_configuration, "get_incompatible_builds", one_build
        )
        monkeypatch.setattr(embedding_configuration, "get_ingestion_job", before_lock)
        report = await vector_run(sessions, None)
        assert report.status == Status.CANCELLED
        assert cursors == [None] and len(report.local_items) == 1

    run(verify())
