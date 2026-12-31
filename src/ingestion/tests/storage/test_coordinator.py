import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlmodel import select

from src.articles.models.storage import SourceType
from src.articles.services import scan_reports, synchronization
from src.articles.tests.ingestion.ioqs import pages, record
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.services import embedding_configuration, ingestion, jobs
from src.ingestion.services import synchronization as shared_scan
from src.ingestion.workers import worker
from src.ingestion.tests import helpers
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
@pytest.mark.parametrize("claimed", [False, True])
def test_coordinator_routes(database, coordinator, monkeypatch, mode, claimed):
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

    resolver = AsyncMock(wraps=embedding_configuration.resolve_embedding_configuration)
    monkeypatch.setattr(
        embedding_configuration, "resolve_embedding_configuration", resolver
    )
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
        if claimed:
            monkeypatch.setattr(worker, "get_settings", lambda: settings)
            job_id = await jobs.start_ingestion_job(
                sessions,
                mode=mode,
                initial_phase=ingestion.resolve_phases(mode)[0],
                page_size=settings.ioqs_page_size,
                queue_only=True,
            )
            # Deliver job 42 twice. Only its first claim may enter the phase plan.
            for _ in range(2):
                await worker.handle_delivery(
                    sessions, job_id=job_id, source_type=SourceType.ARTICLE
                )
        else:
            kwargs = {} if mode == IngestionMode.FULL else {"mode": mode}
            job_id = await helpers.run_ingestion(sessions, settings=settings, **kwargs)
        job = await only_job(sessions)
        assert job.attempts == 1
        assert events == expected
        assert resolver.await_count == int(bool(snapshots))
        if mode == IngestionMode.FULL:
            assert snapshots[0] is snapshots[1]
        assert job.id == job_id and job.mode == mode
        assert job.status == IngestionJobStatus.COMPLETED and job.finished_at
        report = await scan_reports.get_article_scan_result(sessions, job_id)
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
        monkeypatch.setattr(synchronization, "get_article_scan_result", fail)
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
            await helpers.run_ingestion(sessions, settings=settings, mode=mode)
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
        if point == "close":
            # PREPARE committed before HTTP cleanup failed. The stale SYNCHRONIZE
            # failure cannot overwrite it. Operator repair requires a confirmed stop.
            assert job.phase == IngestionPhase.PREPARE
            assert job.status == IngestionJobStatus.RUNNING and job.finished_at is None
            return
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
    "point",
    [
        "before_creation",
        "creation",
        "before_finalization",
        "finalization",
        "report",
        "prepare",
        "before_transition",
        "transition",
    ],
)
def test_coordinator_cancellation(database, coordinator, monkeypatch, point):
    run, sessions = database
    settings, events = coordinator
    operation = point.removeprefix("before_")
    owner, name = {
        "creation": (helpers, "start_ingestion_job"),
        "finalization": (shared_scan, "complete_synchronization"),
        "report": (synchronization, "get_article_scan_result"),
        "prepare": (ingestion, "prepare_articles"),
        "transition": (ingestion, "finish_processing_phase"),
    }[operation]
    original = getattr(owner, name)

    async def ready(*args, **kwargs):
        return None

    async def verify():
        reached = asyncio.Event()
        release = asyncio.Event()

        async def pause(*args, **kwargs):
            # Simulate interruption just before the operation or after its commit.
            if point in ("creation", "finalization", "transition"):
                await original(*args, **kwargs)
            reached.set()
            await release.wait()

        if operation == "transition":
            monkeypatch.setattr(ingestion, "prepare_articles", ready)
        monkeypatch.setattr(owner, name, pause)
        task = asyncio.create_task(helpers.run_ingestion(sessions, settings=settings))
        await asyncio.wait_for(reached.wait(), timeout=10)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert events == (
            [] if operation == "creation" else ["open", "synchronize", "close"]
        )
        if point == "before_creation":
            async with sessions() as session:
                assert (await session.exec(select(IngestionJob))).all() == []
            return

        job = await only_job(sessions)
        # After commit, the caller may lack the ID or still hold the previous
        # phase. Preserve the committed RUNNING job for confirmed-stop repair.
        if point in ("creation", "finalization", "transition"):
            assert job.status == IngestionJobStatus.RUNNING and job.finished_at is None
        else:
            assert job.status == IngestionJobStatus.FAILED and job.finished_at
        assert job.phase.value == {
            "creation": "synchronize",
            "before_finalization": "synchronize",
            "transition": "chunk",
        }.get(point, "prepare")
        assert job.inventory_complete == (
            point not in ("creation", "before_finalization")
        )

    run(verify())


def test_page_size_mismatch(database, coordinator):
    run, sessions = database
    settings, events = coordinator

    async def verify():
        job_id = await jobs.start_ingestion_job(
            sessions,
            mode=IngestionMode.FULL,
            initial_phase=IngestionPhase.SYNCHRONIZE,
            page_size=2,
        )
        # A new default of 20 conflicts with the admitted size of 2.
        settings.ioqs_page_size = 20
        with pytest.raises(ValueError, match="IOQS page size does not match"):
            await ingestion.execute_ingestion(
                sessions, job_id=job_id, mode=IngestionMode.FULL, settings=settings
            )
        job = await only_job(sessions)
        assert events == ["open", "close"]
        assert job.page_size == 2 and job.next_page == 1 and not job.inventory_complete
        assert job.status == IngestionJobStatus.FAILED and job.finished_at

    run(verify())
