"""Exercise the actual dashboard forms with a session and simulated publication."""

from typing import Literal
from unittest.mock import AsyncMock

import pytest
from bs4 import Tag

from src.articles.models.storage import SourceType
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.auth.services.sessions import csrf_token
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus as Status,
)
from src.ingestion.services import publication
from src.ingestion.services.dispatch import (
    ArticleDispatchError,
    ArticleDispatchRejectedError,
)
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


def action_path(
    html: Tag, action: Literal["recover", "cancel", "replace"], job_id: int
) -> str:
    form = element(html, f'dialog[x-ref="{action}"] form')
    assert not html.select("#job-detail dialog") and not form.select("[name], [x-html]")
    assert form["hx-params"] == "none" and not form.has_attr("hx-ext")
    assert form["hx-sync"] == "this:drop" and form["hx-swap"] == "none"
    assert "X-CSRF-Token" in attribute(form, "hx-on::config-request")
    guard = attribute(form, "@htmx:before-request")
    assert all(
        token in guard
        for token in (
            "pending",
            "result",
            "preventDefault",
            "can" + action.capitalize(),
        )
    )
    assert f"#{job_id}" in form.text and "Full" in form.text
    path = attribute(form, "hx-post")
    assert path == f"/ingestion/articles/jobs/{job_id}/{action}"
    return path


@pytest.mark.parametrize("status", [Status.QUEUED, Status.RUNNING])
def test_cancellation_and_polling(
    dashboard: Dashboard, status: Status, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, sessions, client, backend = dashboard
    dispatch = AsyncMock()
    monkeypatch.setattr(publication, "dispatch_article_ingestion", dispatch)

    async def verify() -> None:
        async with sessions.begin() as db:
            db.add(article_job(status))
        page = await read_page(client, JOBS + "/42?page=2")
        poll = attribute(element(page, "#job-refresh"), "hx-get")
        path = action_path(page, "cancel", 42)
        backend.session_exists.return_value = False
        assert (await client.post(path, headers=HEADERS)).status_code == 401
        backend.session_exists.return_value = True
        assert (await client.post(path, headers=HX)).status_code == 403
        assert (await client.post(path, headers=HEADERS, json={})).status_code == 422
        response = await client.post(path, headers=HEADERS)
        expected = "cancelled" if status == Status.QUEUED else "running"
        assert response.status_code == 202 and response.json() == {
            "job_id": 42,
            "status": expected,
        }
        update = await read_page(client, poll, fragment=True)
        assert element(update, "#cancel-reason")["x-init"] == "canCancel = false"
        if status == Status.QUEUED:
            assert "Cancelled." in update.text and not update.select(
                "#job-refresh[hx-get]"
            )
            assert (await client.post(path, headers=HEADERS)).status_code == 409
        else:
            assert "already pending" in update.text and update.select_one(
                "#job-refresh[hx-get]"
            )
        dispatch.assert_not_awaited()

    run(verify())


@pytest.mark.parametrize("outcome", ["confirmed", "unconfirmed", "rejected"])
def test_replacement_and_delivery_recovery(
    dashboard: Dashboard,
    outcome: Literal["confirmed", "unconfirmed", "rejected"],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, sessions, client, _ = dashboard
    errors = {
        "unconfirmed": ArticleDispatchError,
        "rejected": ArticleDispatchRejectedError,
    }
    error = errors.get(outcome)
    dispatch = AsyncMock(side_effect=error("private message") if error else None)
    monkeypatch.setattr(publication, "dispatch_article_ingestion", dispatch)

    async def verify() -> None:
        async with sessions.begin() as db:
            original = article_job(Status.RUNNING, None)
            db.add(original)
            await db.flush()
            old_id = original.id
            assert old_id is not None
            db.add(
                IngestionJobItem(
                    job_id=old_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=17,
                    title="retained title",
                    failed=True,
                )
            )
        url = f"{JOBS}/{old_id}"
        page = await read_page(client, url)
        replace = action_path(page, "replace", old_id)
        assert (await client.post(replace, headers=HEADERS)).status_code == 409
        # A poll can expose replacement without replacing the confirmation dialog.
        async with sessions.begin() as db:
            saved = await db.get(IngestionJob, old_id)
            assert saved
            saved.status = Status.FAILED
        failed = await read_page(client, url + "/progress", fragment=True)
        assert not failed.select("#job-refresh[hx-get]")
        assert element(failed, "#replace-reason")["x-init"] == "canReplace = true"
        assert (
            await client.post(action_path(page, "cancel", old_id), headers=HEADERS)
        ).status_code == 409

        response = await client.post(replace, headers=HEADERS)
        assert (
            response.status_code == (503 if error else 202)
            and "private message" not in response.text
        )
        data = response.json()["detail"] if error else response.json()
        new_id = data["job_id"]
        assert isinstance(new_id, int) and new_id != old_id
        if error:
            assert data["dispatch_outcome"] == outcome
        dispatch.assert_awaited_once_with(new_id)
        assert (await client.post(replace, headers=HEADERS)).status_code == 409
        blocked = await read_page(client, url)
        assert (
            "retained title" in blocked.text and f"#{new_id} is active" in blocked.text
        )

        new_url = f"{JOBS}/{new_id}"
        queued = await read_page(client, new_url)
        assert (
            "0 job items" in queued.text
            and "grace" in element(queued, "#recovery-reason").text
        )
        recover = action_path(queued, "recover", new_id)
        assert (await client.post(recover, headers=HEADERS)).status_code == 409
        async with sessions.begin() as db:
            job = await db.get(IngestionJob, new_id)
            assert job and job.mode == original.mode and job.attempts == 0
            job.created_at = original.created_at
        ready = await read_page(client, new_url + "/progress", fragment=True)
        assert element(ready, "#recovery-reason")["x-init"] == "canRecover = true"
        result = await client.post(recover, headers=HEADERS)
        assert result.status_code == response.status_code
        assert (result.json()["detail"] if error else result.json())["job_id"] == new_id
        assert (await client.post(recover, headers=HEADERS)).status_code == 409
        cooldown = await read_page(client, new_url + "/progress", fragment=True)
        assert "cooldown" in element(cooldown, "#recovery-reason").text
        assert dispatch.await_count == 2
        dispatch.assert_awaited_with(new_id)

    run(verify())
