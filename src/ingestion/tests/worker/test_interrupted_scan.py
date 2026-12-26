"""Follow an interrupted delivery from protected admission to a fresh replacement."""

from dataclasses import replace
from functools import partial
from unittest.mock import AsyncMock, call

import httpx
import pytest
from sqlmodel import select

from src.articles.models.storage import Article, ArticleIndexingStatus, SourceType
from src.articles.repositories.indexing import IndexingCandidate
from src.articles.services import preparation
from src.articles.services.cleaning import CleanArticle
from src.articles.services.scan_reports import get_article_scan_result
from src.articles.services.synchronization import run_article_scan
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.articles.tests.ingestion.ioqs import pages, record
from src.core.config.settings import Settings
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobStatus as Status
from src.ingestion.services import publication
from src.ingestion.tests.storage.dashboard_examples import Dashboard
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.ingestion.workers import worker


def test_replace_interrupted_scan(
    dashboard: Dashboard,
    postgres_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, sessions, client, _ = dashboard
    client.headers["Authorization"] = "test-only"
    root = "/ingestion/articles"
    dispatch = AsyncMock()
    monkeypatch.setattr(publication, "dispatch_article_ingestion", dispatch)
    monkeypatch.setattr(worker, "get_settings", lambda: postgres_settings)

    class WorkerStopped(BaseException):
        """Simulate process loss before normal exception or cancellation cleanup."""

    size = postgres_settings.ioqs_page_size
    inventory = pages([record(i) for i in range(1, size + 2)], size=size)
    requested: list[int] = []

    def respond(request: httpx.Request) -> httpx.Response:
        page = int(request.url.path.rsplit("/", 1)[-1])
        requested.append(page)
        if len(requested) == 1:
            # Article 99 is absent from the next inventory. Only a complete scan may delete it.
            return httpx.Response(200, json=pages([record(99)], size=size)[0])
        if requested == [1, 1, 2]:
            raise WorkerStopped
        return httpx.Response(200, json=inventory[page - 1])

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)),
    )

    async def deliver(job_id: int) -> None:
        await worker.handle_delivery(
            sessions, job_id=job_id, source_type=SourceType.ARTICLE
        )

    async def verify() -> None:
        await run_article_scan(sessions, postgres_settings)
        response = await client.post(root, json={"mode": "prepare_only"})
        assert response.status_code == 202
        old_id: int = response.json()["job_id"]
        path = f"{root}/jobs/{old_id}"
        with pytest.raises(WorkerStopped):
            await deliver(old_id)

        # Page one committed. Page two never arrived, so preparation must not start.
        interrupted = await get_article_scan_result(sessions, old_id)
        assert (
            interrupted.status == Status.RUNNING and not interrupted.inventory_complete
        )
        assert (
            interrupted.pages == 1
            and interrupted.inserted == size
            and not interrupted.missing
        )
        async with sessions() as db:
            articles = (await db.exec(select(Article))).all()
            assert {a.upstream_id for a in articles} == {99, *range(1, size + 1)}
            assert all(
                a.indexing_status == ArticleIndexingStatus.PENDING for a in articles
            )

        assert (await client.post(path + "/replace")).status_code == 409
        repair = await client.post(path + "/repair", json={"worker_stopped": True})
        assert repair.status_code == 200 and repair.json() == {
            "job_id": old_id,
            "status": "failed",
        }
        await deliver(old_id)
        assert requested == [1, 1, 2]
        dispatch.assert_awaited_once_with(old_id)

        replacement = await client.post(path + "/replace")
        assert replacement.status_code == 202
        new_id: int = replacement.json()["job_id"]
        assert new_id != old_id and dispatch.await_args_list == [
            call(old_id),
            call(new_id),
        ]
        await deliver(new_id)
        assert requested == [1, 1, 2, 1, 2]
        finished = await get_article_scan_result(sessions, new_id)
        assert finished.mode == interrupted.mode and finished.status == Status.COMPLETED
        assert (
            finished.inventory_complete
            and finished.unchanged == size
            and finished.inserted == 1
        )
        assert [item.upstream_id for item in finished.missing] == [99]
        assert await get_article_scan_result(sessions, old_id) == replace(
            interrupted, status=Status.FAILED
        )

    run(verify())


def test_replace_interrupted_preparation(
    dashboard: Dashboard,
    postgres_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, sessions, client, _ = dashboard
    client.headers["Authorization"] = "test-only"
    root = "/ingestion/articles"
    monkeypatch.setattr(publication, "dispatch_article_ingestion", AsyncMock())
    monkeypatch.setattr(worker, "get_settings", lambda: postgres_settings)
    inventory = pages([record(17), record(18)], size=postgres_settings.ioqs_page_size)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=inventory[0])
    )
    monkeypatch.setattr(
        httpx, "AsyncClient", partial(httpx.AsyncClient, transport=transport)
    )

    class WorkerStopped(BaseException):
        """Interrupt after cleaning the second article but before committing it."""

    persist = preparation._persist_preparation
    writes: list[int] = []

    async def interrupt(
        factory: SessionFactory,
        *,
        job_id: int,
        candidate: IndexingCandidate,
        cleaned: CleanArticle | None,
    ) -> bool:
        writes.append(candidate.upstream_id)
        if len(writes) == 2:
            raise WorkerStopped
        return await persist(
            factory, job_id=job_id, candidate=candidate, cleaned=cleaned
        )

    attempts = AsyncMock(side_effect=interrupt)
    monkeypatch.setattr(preparation, "_persist_preparation", attempts)

    async def verify() -> None:
        response = await client.post(root, json={"mode": "prepare_only"})
        old_id = response.json()["job_id"]
        path = f"{root}/jobs/{old_id}"
        with pytest.raises(WorkerStopped):
            await worker.handle_delivery(
                sessions, job_id=old_id, source_type=SourceType.ARTICLE
            )
        assert writes == [17, 18]
        late = attempts.await_args_list[-1]
        repair = await client.post(path + "/repair", json={"worker_stopped": True})
        assert repair.json() == {"job_id": old_id, "status": "failed"}
        # The old result for 18 must be rejected even though its article is still current.
        with pytest.raises(RuntimeError, match="no longer eligible"):
            await persist(*late.args, **late.kwargs)
        await worker.handle_delivery(
            sessions, job_id=old_id, source_type=SourceType.ARTICLE
        )
        async with sessions() as db:
            rows = (await db.exec(select(Article).order_by(Article.id))).all()
            assert [a.indexing_status for a in rows] == [
                ArticleIndexingStatus.CLEANED,
                ArticleIndexingStatus.PENDING,
            ]

        new_id = (await client.post(path + "/replace")).json()["job_id"]
        await worker.handle_delivery(
            sessions, job_id=new_id, source_type=SourceType.ARTICLE
        )
        result = await get_article_scan_result(sessions, new_id)
        assert (
            result.status == Status.COMPLETED
            and result.unchanged == 2
            and not result.failed
        )
        assert writes == [17, 18, 18]  # Reuse 17, finish 18 on the fresh job.
        assert (await get_article_scan_result(sessions, old_id)).status == Status.FAILED

    run(verify())
