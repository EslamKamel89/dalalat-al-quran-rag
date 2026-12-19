import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlmodel import select

from src.articles.services import mirroring
from src.articles.tests.ingestion.ioqs import pages, record
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.services import ingestion, jobs
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401


async def only_job(sessions):
    async with sessions() as session:
        return (await session.exec(select(IngestionJob))).one()


@pytest.fixture
def coordinator(monkeypatch):
    events = []
    settings = Settings(_env_file=None, ioqs_page_size=2, openai_api_key=None)

    def respond(request):
        events.append("synchronize")
        return httpx.Response(200, json=pages([record(17)])[0])

    class Client(httpx.AsyncClient):
        def __init__(self):
            events.append("open")
            super().__init__(transport=httpx.MockTransport(respond))

        async def __aexit__(self, *args):
            await super().__aexit__(*args)
            assert self.is_closed
            events.append("close")

    monkeypatch.setattr(httpx, "AsyncClient", Client)
    return settings, events


@pytest.mark.parametrize("mode", list(IngestionMode))
def test_coordinator_routes(database, coordinator, monkeypatch, mode):
    run, sessions = database
    settings, events = coordinator
    sync = ["open", "synchronize", "close"]
    expected = {
        IngestionMode.SYNC_ONLY: sync,
        IngestionMode.PREPARE_ONLY: sync + ["prepare"],
        IngestionMode.CHUNK_ONLY: sync + ["prepare", "chunk"],
        IngestionMode.FULL: sync + ["prepare", "chunk", "embed"],
        IngestionMode.EMBED_ONLY: ["embed"],
    }[mode]

    resolver = AsyncMock(wraps=jobs.resolve_embedding_configuration)
    monkeypatch.setattr(jobs, "resolve_embedding_configuration", resolver)
    snapshots = []

    def substitute(name):
        async def process(
            factory, *, job_id, settings, configuration=None, embed_batch=None
        ):
            assert callable(embed_batch) == (name == "embed")
            job = await only_job(factory)
            assert job.id == job_id and job.phase.value == name
            assert job.status == IngestionJobStatus.RUNNING
            assert job.inventory_complete == (mode != IngestionMode.EMBED_ONLY)
            if name == "prepare":
                assert job.embedding_model_id is configuration is None
            else:
                assert job.embedding_model_id == configuration.id
                snapshots.append(configuration)
                settings.active_embedding_model = "changed-after-resolution"
            events.append(name)

        return process

    for name in ("prepare", "chunk", "embed"):
        monkeypatch.setattr(ingestion, name + "_articles", substitute(name))

    async def verify():
        kwargs = {} if mode == IngestionMode.FULL else {"mode": mode}
        job_id = await ingestion.run_ingestion(sessions, settings=settings, **kwargs)
        job = await only_job(sessions)
        assert events == expected
        assert resolver.await_count == int(bool(snapshots))
        if mode == IngestionMode.FULL:
            assert snapshots[0] is snapshots[1]
        assert job.id == job_id and job.mode == mode
        assert job.status == IngestionJobStatus.COMPLETED and job.finished_at
        report = await mirroring.get_article_scan_result(sessions, job_id)
        assert (
            report.observed == report.inserted == int(mode != IngestionMode.EMBED_ONLY)
        )

    run(verify())


@pytest.mark.parametrize(
    "point",
    ["setup", "request", "report", "close", "prepare", "chunk", "embed", "stale"],
)
def test_coordinator_errors(database, coordinator, monkeypatch, point):
    run, sessions = database
    settings, events = coordinator

    def fail(*args, **kwargs):
        raise RuntimeError("injected")

    async def stale(factory, *, job_id, settings):
        await ingestion.finish_processing_phase(
            factory, job_id=job_id, phase=IngestionPhase.PREPARE
        )
        fail()

    if point == "setup":
        monkeypatch.setattr(ingestion, "IOQSArticleClient", fail)
    elif point == "request":

        async def broken_request(*args, **kwargs):
            events.append("synchronize")
            fail()

        monkeypatch.setattr(httpx.AsyncClient, "get", broken_request)
    elif point == "prepare":
        monkeypatch.setattr(ingestion, "prepare_articles", fail)
    elif point == "chunk":
        monkeypatch.setattr(ingestion, "chunk_articles", fail)
    elif point == "embed":
        monkeypatch.setattr(ingestion, "embed_articles", fail)
    elif point == "report":
        monkeypatch.setattr(mirroring, "get_article_scan_result", fail)
    elif point == "close":
        close = httpx.AsyncClient.__aexit__

        async def broken_close(*args):
            await close(*args)
            fail()

        monkeypatch.setattr(httpx.AsyncClient, "__aexit__", broken_close)
    elif point == "stale":
        monkeypatch.setattr(ingestion, "prepare_articles", stale)

    async def verify():
        mode = IngestionMode.EMBED_ONLY if point == "embed" else IngestionMode.FULL
        with pytest.raises(RuntimeError, match="injected"):
            await ingestion.run_ingestion(sessions, settings=settings, mode=mode)
        job = await only_job(sessions)
        assert events == (
            []
            if point == "embed"
            else (
                ["open", "close"]
                if point == "setup"
                else ["open", "synchronize", "close"]
            )
        )
        assert job.inventory_complete == (point not in ("setup", "request", "embed"))
        if point == "stale":
            # Another caller owns CHUNK. The old PREPARE handler cannot fail it.
            assert (
                job.phase == IngestionPhase.CHUNK
                and job.status == IngestionJobStatus.RUNNING
            )
            return
        assert job.status == IngestionJobStatus.FAILED and job.finished_at
        assert job.phase.value == {
            "setup": "synchronize",
            "request": "synchronize",
            "chunk": "chunk",
            "embed": "embed",
        }.get(point, "prepare")

    run(verify())


@pytest.mark.parametrize(
    "point", ["creation", "finalization", "report", "prepare", "transition"]
)
def test_coordinator_cancellation(database, coordinator, monkeypatch, point):
    run, sessions = database
    settings, events = coordinator
    owner, name = {
        "creation": (ingestion, "start_ingestion_job"),
        "finalization": (mirroring, "_complete_article_synchronization"),
        "report": (mirroring, "get_article_scan_result"),
        "prepare": (ingestion, "prepare_articles"),
        "transition": (ingestion, "finish_processing_phase"),
    }[point]
    original = getattr(owner, name)

    async def ready(*args, **kwargs):
        return None

    async def verify():
        reached = asyncio.Event()
        release = asyncio.Event()

        async def pause(*args, **kwargs):
            result = (
                None
                if point in ("prepare", "report")
                else await original(*args, **kwargs)
            )
            reached.set()
            await release.wait()
            return result

        if point == "transition":
            monkeypatch.setattr(ingestion, "prepare_articles", ready)
        monkeypatch.setattr(owner, name, pause)
        task = asyncio.create_task(ingestion.run_ingestion(sessions, settings=settings))
        await asyncio.wait_for(reached.wait(), timeout=10)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        job = await only_job(sessions)
        assert job.status == IngestionJobStatus.FAILED and job.finished_at
        assert job.phase.value == {
            "creation": "synchronize",
            "transition": "chunk",
        }.get(point, "prepare")
        assert job.inventory_complete == (point != "creation")
        assert events == (
            [] if point == "creation" else ["open", "synchronize", "close"]
        )

    run(verify())
