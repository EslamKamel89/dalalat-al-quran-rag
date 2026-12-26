"""Verify explicit repair against committed article jobs through the real management route."""

from asyncio import gather
from unittest.mock import AsyncMock

import pytest

from src.articles.models.storage import SourceType
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.auth.services.sessions import csrf_token
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus as Status,
)
from src.ingestion.services import publication
from src.ingestion.tests.storage.dashboard_examples import (
    HX,
    JOBS,
    Dashboard,
    article_job,
    attribute,
    element,
    read_page,
)
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401

HEADERS = {**HX, "X-CSRF-Token": csrf_token("example")}
CONFIRMED = {"worker_stopped": True}
ROOT = "/ingestion/articles/jobs"


@pytest.mark.parametrize("pending", [False, True])
def test_repair_from_jobs_list(
    dashboard: Dashboard,
    pending: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, sessions, client, _ = dashboard
    dispatch = AsyncMock()
    monkeypatch.setattr(publication, "dispatch_article_ingestion", dispatch)

    async def verify() -> None:
        async with sessions.begin() as db:
            job = article_job(Status.RUNNING)
            job.next_page, job.expected_total, job.inventory_complete = 2, 1, True
            db.add(job)
            await db.flush()
            db.add(
                IngestionJobItem(
                    job_id=42,
                    source_type=SourceType.ARTICLE,
                    upstream_id=17,
                    title="Saved article",
                    failed=True,
                )
            )

        page = await read_page(client, JOBS)
        form = element(page, 'dialog[x-ref="repair"] form')
        path = attribute(form, "hx-post")
        assert path == f"{ROOT}/42/repair"
        assert (
            element(form, "h3").get_text(strip=True)
            == "Are you sure you want to repair job #42?"
        )
        assert element(form, 'button[type="button"]').get_text(strip=True) == "Cancel"
        assert (
            element(form, 'button[type="submit"]').get_text(strip=True)
            == "Yes, repair job"
        )
        assert "administrator has confirmed" in form.text
        assert not form.select('input[type="checkbox"]')
        confirmation = element(form, 'input[type="hidden"][name="worker_stopped"]')
        assert confirmation["value"] == "true"
        assert form["hx-ext"] == "job-json" and form["hx-sync"] == "this:drop"
        assert "X-CSRF-Token" in attribute(form, "hx-on::config-request")
        guard = attribute(form, "@htmx:before-request")
        assert all(
            key in guard for key in ("pending", "result", "canRepair", "preventDefault")
        )
        assert (await client.post(path, headers=HX, json=CONFIRMED)).status_code == 403

        # Job 42 may receive a cancellation after the operator opens the dialog.
        if pending:
            assert (
                await client.post(f"{ROOT}/42/cancel", headers=HEADERS)
            ).status_code == 202
        async with sessions() as db:
            before = await db.get(IngestionJob, 42)
            assert before and before.status == Status.RUNNING
            snapshot = before.model_dump(
                exclude={"status", "finished_at", "cancelled_at"}
            )

        # Two operators confirm the same job. Only the first may commit a repair.
        responses = await gather(
            *(client.post(path, headers=HEADERS, json=CONFIRMED) for _ in range(2))
        )
        success, conflict = sorted(responses, key=lambda response: response.status_code)
        expected = Status.CANCELLED if pending else Status.FAILED
        assert success.status_code == 200 and conflict.status_code == 409
        assert success.json() == {"job_id": 42, "status": expected.value}
        async with sessions() as db:
            saved = await db.get(IngestionJob, 42)
            assert saved and saved.status == expected and saved.finished_at
            assert saved.cancelled_at == (saved.finished_at if pending else None)
            assert saved.model_dump(include=set(snapshot)) == snapshot
            item = await db.get(IngestionJobItem, (42, SourceType.ARTICLE, 17))
            assert item and item.title == "Saved article" and item.failed
        refreshed = await read_page(client, attribute(element(form, "a"), "href"))
        assert not refreshed.select('dialog[x-ref="repair"]')
        dispatch.assert_not_called()

    run(verify())


def test_repair_requires_explicit_confirmation(dashboard: Dashboard) -> None:
    run, sessions, client, _ = dashboard

    async def verify() -> None:
        async with sessions.begin() as db:
            db.add(article_job(Status.RUNNING))
        path = f"{ROOT}/42/repair"
        assert (await client.post(path, headers=HEADERS)).status_code == 422
        for body in (
            {},
            {"worker_stopped": False},
            {"worker_stopped": 1},
            {"worker_stopped": "true"},
            {**CONFIRMED, "status": "failed"},
        ):
            assert (
                await client.post(path, headers=HEADERS, json=body)
            ).status_code == 422
        async with sessions() as db:
            saved = await db.get(IngestionJob, 42)
            assert (
                saved and saved.status == Status.RUNNING and saved.finished_at is None
            )

    run(verify())


def test_repair_rejects_ineligible_jobs(dashboard: Dashboard) -> None:
    run, sessions, client, _ = dashboard

    async def verify() -> None:
        # None of these IDs may be substituted for the requested running article job.
        other = article_job(Status.RUNNING, 43)
        other.source_type = SourceType.TAG
        jobs = [article_job(Status.QUEUED), other, article_job(Status.COMPLETED, 44)]
        snapshots = {job.id: job.model_dump() for job in jobs}
        async with sessions.begin() as db:
            db.add_all(jobs)
        for key in (42, 43, 44, 999):
            response = await client.post(
                f"{ROOT}/{key}/repair", headers=HEADERS, json=CONFIRMED
            )
            assert response.status_code == 409
        async with sessions() as db:
            for key, snapshot in snapshots.items():
                saved = await db.get(IngestionJob, key)
                assert saved and saved.model_dump() == snapshot

    run(verify())
