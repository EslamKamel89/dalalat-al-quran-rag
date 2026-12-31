import asyncio
import json
from datetime import timedelta
from functools import partial
from unittest.mock import AsyncMock

import httpx
import httpx2
import pytest
from pydantic import SecretStr
from sqlmodel import select

from src.articles.clients.ioqs import IOQSPaginationError
from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus as State,
    DocumentGeneration,
    DocumentGenerationStatus,
)
from src.articles.services.scan_reports import get_article_scan_result
from src.articles.tests.ingestion.ioqs import pages, record
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus,
    IngestionMode as Mode,
    IngestionPhase as Phase,
)
from src.ingestion.services import ingestion
from src.ingestion.tests import helpers
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.clients.embeddings import embedding_phase
from src.embeddings.models.embeddings import ChunkEmbedding
from src.embeddings.tests.clients.test_embeddings import mock_factory


@pytest.fixture
def pipeline(database, monkeypatch):
    run, sessions = database
    clients = []
    responses = []
    requests = []
    blocked = asyncio.Event()
    settings = Settings(
        _env_file=None,
        ioqs_page_size=2,
        indexing_batch_size=1,
        embedding_batch_size=2,
        embedding_concurrency=1,
        openai_api_key=SecretStr("fixture"),
    )
    pin = AsyncMock(wraps=ingestion.pin_embedding_configuration)
    monkeypatch.setattr(ingestion, "pin_embedding_configuration", pin)
    outcome = "ok"

    async def send(self, request, **kwargs):
        assert request.url.host == "ioqs.org" and responses
        return httpx.Response(200, json=responses.pop(0), request=request)

    async def respond(request):
        inputs = json.loads(request.content)["input"]
        requests.append(len(inputs))
        if outcome == "block":
            blocked.set()
            await asyncio.Event().wait()
        rows = [
            {"index": i, "embedding": [float(i + 1)] * 3072}
            for i in reversed(range(len(inputs)))
        ]
        if outcome == "partial" and len(inputs) == 1:
            rows = []
        return httpx2.Response(200, json={"data": rows})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(
        ingestion,
        "embedding_phase",
        partial(embedding_phase, client_factory=mock_factory(respond, clients)),
    )

    async def invoke(mode, records=None, behavior="ok"):
        nonlocal outcome
        outcome = behavior
        assert not responses
        if mode != Mode.EMBED_ONLY:
            responses.extend(pages(records))
        before = pin.await_count
        previous = len(clients)
        try:
            job_id = await helpers.run_ingestion(sessions, settings=settings, mode=mode)
        finally:
            assert not responses and all(c.is_closed for c in clients)
            assert len(clients) - previous <= 1
        report = await get_article_scan_result(sessions, job_id)
        assert report.mode == mode and report.status == IngestionJobStatus.COMPLETED
        assert report.phase == ingestion.resolve_phases(mode)[-1]
        pinned = mode in (Mode.CHUNK_ONLY, Mode.EMBED_ONLY, Mode.FULL)
        assert pin.await_count - before == int(pinned)
        assert (report.embedding_model_id is not None) == pinned
        assert (
            report.inventory_applicable
            == report.inventory_complete
            == (mode != Mode.EMBED_ONLY)
        )
        if mode == Mode.EMBED_ONLY:
            assert report.observed == report.pages == report.missing_count == 0
            assert not any(report.by_action().values())
        else:
            assert report.observed == len(records) and not report.local_items
        return report

    return run, sessions, invoke, requests, blocked


def test_split_modes_and_empty_replay(pipeline):
    run, sessions, invoke, requests, _ = pipeline
    records = [record(17), record(18, description="<p>...</p>"), record(19)]

    async def verify():
        for mode, state in [
            (Mode.SYNC_ONLY, State.PENDING),
            (Mode.PREPARE_ONLY, State.CLEANED),
            (Mode.CHUNK_ONLY, State.CHUNKED),
        ]:
            report = await invoke(mode, records)
            assert (
                report.inserted if mode == Mode.SYNC_ONLY else report.unchanged
            ) == 3
            async with sessions() as session:
                articles = (
                    await session.exec(select(Article).order_by(Article.upstream_id))
                ).all()
                assert [a.indexing_status for a in articles] == [
                    state,
                    State.PENDING if mode == Mode.SYNC_ONLY else State.SKIPPED,
                    state,
                ]
                assert (
                    all(a.active_generation_id is None for a in articles)
                    and not requests
                )
        local = await invoke(Mode.EMBED_ONLY)
        assert local.embedding_model_id == report.embedding_model_id and requests == [2]
        assert [i.upstream_id for i in local.local_items] == [17, 19]
        assert all(i.action is None and not i.failed for i in local.local_items)
        empty = await invoke(Mode.EMBED_ONLY)
        assert not empty.local_items and not empty.inventory_applicable
        # Both jobs have zero observations. Only the failed scan expected inventory.
        with pytest.raises(IOQSPaginationError, match="Empty IOQS"):
            await invoke(Mode.FULL, [])
        async with sessions() as session:
            interrupted = (
                await session.exec(
                    select(IngestionJob).where(
                        IngestionJob.status == IngestionJobStatus.FAILED
                    )
                )
            ).one()
        scan = await get_article_scan_result(sessions, interrupted.id)
        assert scan.inventory_applicable and not scan.inventory_complete
        assert scan.phase == Phase.SYNCHRONIZE and scan.observed == 0
        assert scan.mode == Mode.FULL and scan.embedding_model_id is None
        assert (await invoke(Mode.FULL, records)).unchanged == 3 and requests == [2]
        assert await get_article_scan_result(sessions, report.job_id) == report

    run(verify())


def test_full_barriers_and_lifecycle(pipeline, monkeypatch):
    run, sessions, invoke, requests, _ = pipeline
    records = [record(i) for i in (17, 18, 19)]
    seen = []

    def observe(name, expected):
        original = getattr(ingestion, name)

        async def check(factory, **kwargs):
            async with sessions() as session:
                job = await session.get(IngestionJob, kwargs["job_id"])
                assert job.inventory_complete and job.next_page == 3
                articles = (await session.exec(select(Article))).all()
                assert len(articles) == 3 and all(
                    a.indexing_status == expected and a.active_generation_id is None
                    for a in articles
                )
                generations = (await session.exec(select(DocumentGeneration))).all()
                if name == "embed_articles":
                    assert len(generations) == 3 and all(
                        g.embedding_model_id
                        == job.embedding_model_id
                        == kwargs["configuration"].id
                        for g in generations
                    )
                else:
                    assert not generations
                assert not (await session.exec(select(ChunkEmbedding))).all()
            seen.append(name)
            return await original(factory, **kwargs)

        return check

    async def verify():
        with monkeypatch.context() as patch:
            for name, state in [
                ("prepare_articles", State.PENDING),
                ("chunk_articles", State.CLEANED),
                ("embed_articles", State.CHUNKED),
            ]:
                patch.setattr(ingestion, name, observe(name, state))
            first = await invoke(Mode.FULL, records, "partial")
        assert seen == ["prepare_articles", "chunk_articles", "embed_articles"]
        assert first.failed == 1 and first.failed_items[0].failed_phase == Phase.EMBED
        async with sessions() as session:
            articles = (await session.exec(select(Article))).all()
            assert sum(a.indexing_status == State.INDEXED for a in articles) == 2
            assert (
                next(
                    a for a in articles if a.indexing_status == State.CHUNKED
                ).active_generation_id
                is None
            )
        retry = await invoke(Mode.FULL, records)
        assert retry.unchanged == 3 and not retry.failed and requests == [2, 1, 1]
        async with sessions() as session:
            article = (
                await session.exec(select(Article).where(Article.upstream_id == 17))
            ).one()
            # A newer upstream version must also pass the local ingestion cutoff.
            version = article.last_ingestion_time + timedelta(seconds=1)
        revised = record(17, updated_at=version.isoformat(), description="<p>تعديل</p>")
        changed = await invoke(Mode.FULL, [revised, record(18)])
        assert changed.updated == 1 and changed.missing_count == 1
        deleted = await invoke(
            Mode.FULL,
            [
                dict(revised, deleted_at=(version + timedelta(seconds=1)).isoformat()),
                record(18),
            ],
        )
        assert deleted.soft_deleted == 1
        restored = await invoke(Mode.FULL, [revised, record(18)])
        assert restored.restored == 1 and requests == [2, 1, 1, 1, 1]
        async with sessions() as session:
            generations = (await session.exec(select(DocumentGeneration))).all()
            assert (
                sum(g.status == DocumentGenerationStatus.RETIRED for g in generations)
                == 3
            )
            assert len((await session.exec(select(ChunkEmbedding))).all()) == 2
        for previous in (first, changed, deleted):
            assert previous == await get_article_scan_result(sessions, previous.job_id)

    run(verify())


def test_embedding_cancellation_and_local_failure_replay(pipeline):
    run, sessions, invoke, requests, blocked = pipeline

    async def verify():
        await invoke(Mode.CHUNK_ONLY, [record(17)])
        task = asyncio.create_task(invoke(Mode.EMBED_ONLY, behavior="block"))
        await asyncio.wait_for(blocked.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        async with sessions() as session:
            job = (
                await session.exec(
                    select(IngestionJob).where(IngestionJob.mode == Mode.EMBED_ONLY)
                )
            ).one()
            assert (
                job.finished_at
                and job.status == IngestionJobStatus.FAILED
                and job.phase == Phase.EMBED
            )
            assert (
                await session.exec(select(Article))
            ).one().indexing_status == State.CHUNKED
        failed = await invoke(Mode.EMBED_ONLY, behavior="partial")
        assert (
            failed.failed_items == failed.local_items
            and failed.failed_items[0].failed_phase == Phase.EMBED
        )
        assert not (await invoke(Mode.EMBED_ONLY)).failed
        await invoke(Mode.SYNC_ONLY, [record(18)])
        assert failed == await get_article_scan_result(sessions, failed.job_id)

    run(verify())


def test_two_syncs_then_full(pipeline):
    run, sessions, invoke, requests, _ = pipeline

    async def verify():
        first = await invoke(Mode.SYNC_ONLY, [record(17), record(18)])
        async with sessions() as db:
            article = (
                await db.exec(select(Article).where(Article.upstream_id == 17))
            ).one()
            version = article.last_ingestion_time + timedelta(seconds=1)
        # Article 17 changes before indexing. Article 18 still needs its first build.
        records = [
            record(17, updated_at=version.isoformat(), description="<p>أحدث نص</p>"),
            record(18),
        ]
        second = await invoke(Mode.SYNC_ONLY, records)
        assert first.inserted == 2 and second.updated == second.unchanged == 1
        assert not requests
        # An identical updated_at now leaves both mirror rows unchanged.
        full = await invoke(Mode.FULL, records)
        assert full.unchanged == 2 and not full.failed and requests == [2]
        async with sessions() as db:
            jobs = (await db.exec(select(IngestionJob).order_by(IngestionJob.id))).all()
            assert [job.id for job in jobs] == [
                first.job_id,
                second.job_id,
                full.job_id,
            ]
            assert all(job.started_at <= job.finished_at for job in jobs)
            assert first == await get_article_scan_result(sessions, first.job_id)
            assert second == await get_article_scan_result(sessions, second.job_id)
            builds = (await db.exec(select(DocumentGeneration))).all()
            rows = (await db.exec(select(Article).order_by(Article.upstream_id))).all()
            assert len(builds) == 2 and {g.id for g in builds} == {
                a.active_generation_id for a in rows
            }
            assert "أحدث نص" in rows[0].cleaned_html

    run(verify())
