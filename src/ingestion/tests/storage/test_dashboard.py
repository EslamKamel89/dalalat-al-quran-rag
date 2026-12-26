"""Protected job history and the session-authenticated start contract."""

import json
import re
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from bs4 import BeautifulSoup
from sqlmodel import select, text

from src.articles.models.storage import SourceType
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.auth.services.sessions import csrf_token
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus as Status,
    IngestionMode as Mode,
    IngestionPhase as Phase,
)
from src.ingestion.repositories.dashboard import read_job_page
from src.ingestion.services import publication
from src.ingestion.services.dispatch import (
    ArticleDispatchError,
    ArticleDispatchRejectedError,
)
from src.ingestion.services.ingestion import resolve_phases
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401

URL = "/diagnostics/ingestion/jobs"
STAMP = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


async def page(client, number=1):
    response = await client.get(URL, params={"page": number})
    assert (
        response.status_code == 200 and response.headers["cache-control"] == "no-store"
    )
    html = BeautifulSoup(response.text, "html.parser")
    assert not html.select("[hx-trigger*='every'], [hx-trigger*='load'], [hx-get]")
    assert "admin_session=" not in response.text and "test-only" not in response.text
    return html


def test_public_landing(dashboard):
    run, _, client, _ = dashboard

    async def verify():
        signed_in = await client.get("/")
        assert signed_in.status_code == 200
        assert (await client.get(URL)).status_code == 200
        client.cookies.clear()
        root = await client.get("/")
        assert root.status_code == 200 and root.text == signed_in.text
        page = BeautifulSoup(root.text, "html.parser")
        assert page.select_one('html[lang="ar"][dir="rtl"][data-theme="dalalat"]')
        assert page.select_one('form[action="/search"] input[required]:not([name])')
        assert page.select_one(f'a[href="{URL}"]')
        denied = await client.get(URL)
        assert denied.status_code == 303 and denied.headers["location"] == "/login"

    run(verify())


@pytest.mark.parametrize("count", [0, 20, 21])
def test_history_bounds(dashboard, count):
    run, sessions, client, _ = dashboard

    async def verify():
        async with sessions.begin() as session:
            for key in range(1, count + 1):
                session.add(
                    IngestionJob(
                        id=key,
                        source_type=SourceType.ARTICLE,
                        page_size=10,
                        status=Status.COMPLETED,
                        phase=Phase.EMBED,
                        created_at=STAMP,
                        started_at=STAMP,
                        finished_at=STAMP + timedelta(hours=25, seconds=9),
                    )
                )
        async with sessions.begin() as session:
            await session.exec(text("SET TRANSACTION READ ONLY"))
            result = await read_job_page(session, 999)
            assert result.active is None and result.total == count
            assert result.pages == (count + 19) // 20
            assert result.page == max(1, result.pages)
            assert all(
                row.elapsed == timedelta(hours=25, seconds=9) for row in result.rows
            )
        for invalid in ("bad", "-1", "0", "9" * 50):
            first = await page(client, invalid)
            assert [a.text for a in first.select("tbody th a")] == [
                f"#{key}" for key in range(count, max(count - 20, 0), -1)
            ]
        assert ("No ingestion history yet." in first.text) == (count == 0)
        assert "No article jobs are queued or running." in first.text
        assert bool(first.select_one('a[rel="next"]')) == (count > 20)
        if count:
            table = first.select_one(
                '[role="region"][aria-labelledby="history-heading"][tabindex="0"] table'
            )
            assert table is not None and table.caption is not None
            assert table.caption.get_text(strip=True)
            assert len(table.select("tbody td.sticky a.btn")) == min(count, 20)
            assert not first.select_one('nav[aria-label="Job history pages"][hx-boost]')
            assert "25:00:09" in first.text
            assert first.select_one("tbody time")["datetime"] == STAMP.isoformat()
        if count > 20:
            last = await page(client, 999)
            assert last.select_one("tbody a").text == "#1"
            assert last.select_one('[rel="prev"]')["href"] == URL + "?page=1"
            assert (
                last.select_one('nav[aria-label="Job history pages"] [aria-current]')[
                    "href"
                ]
                == URL + "?page=2"
            )
            assert not last.select_one('[rel="next"]')

    run(verify())


@pytest.mark.parametrize("running", [False, True])
def test_active_outside_history(dashboard, running):
    run, sessions, client, _ = dashboard

    async def verify():
        async with sessions.begin() as session:
            for key in range(1, 21):
                session.add(
                    IngestionJob(
                        id=key,
                        source_type=SourceType.ARTICLE,
                        page_size=10,
                        status=Status.FAILED,
                        phase=Phase.CHUNK,
                        created_at=STAMP,
                        started_at=STAMP,
                    )
                )
            # Job 42 stays visible on page two. Newer tag work cannot replace it.
            for key, resource in ((42, SourceType.ARTICLE), (43, SourceType.TAG)):
                session.add(
                    IngestionJob(
                        id=key,
                        source_type=resource,
                        mode=Mode.EMBED_ONLY,
                        phase=Phase.EMBED,
                        page_size=10,
                        created_at=STAMP,
                        status=Status.RUNNING if running else Status.QUEUED,
                        started_at=STAMP if running else None,
                        attempts=int(running),
                        cancellation_requested_at=STAMP if running else None,
                    )
                )
            await session.flush()
            for resource in (SourceType.ARTICLE, SourceType.TAG):
                session.add(
                    IngestionJobItem(
                        job_id=42,
                        source_type=resource,
                        upstream_id=17,
                        failed=True,
                        failed_phase=Phase.SYNCHRONIZE,
                        title="<script>private-title</script>",
                    )
                )
        async with sessions() as session:
            result = await read_job_page(session, 2)
            assert [row.job.id for row in result.rows] == [2, 1]
            assert all(
                row.failed_items == 0 and row.elapsed is None for row in result.rows
            )
            assert result.active.job.id == 42 and result.active.failed_items == 1
            assert result.active.elapsed == (
                result.refreshed_at - STAMP if running else None
            )
        html = await page(client, 2)
        assert "Job #42" in html.text and "Failed items: 1" in html.text
        assert "private-title" not in str(html)
        assert ("Cancellation requested" in html.text) == running
        repair = html.select_one('dialog[x-ref="repair"] form')
        assert bool(repair) == running
        if running:
            assert repair["hx-post"] == "/ingestion/articles/jobs/42/repair"
            assert repair.select_one("a")["href"] == URL + "?page=2"
        assert html.select_one('button[aria-describedby="start-reason"][disabled]')
        assert not html.select_one('form[hx-post="/ingestion/articles"]')
        assert html.find("a", href=URL + "?page=2").get_text(strip=True) == "Refresh"
        phases = html.select('ol[aria-label="Recorded phases for job 42"] li')
        assert [li.span.get_text(strip=True) for li in phases] == [
            "Not applicable",
            "Not applicable",
            "Not applicable",
            "Current" if running else "Pending",
        ]
        assert bool(html.select_one('[aria-current="step"]')) == running

    run(verify())


def test_confirmation_contract(dashboard):
    run, _, client, _ = dashboard
    html = run(page(client))
    picker = html.select_one('dialog[x-ref="start"] form')
    confirm = html.select_one('dialog[x-ref="confirmation"] form')
    state = picker.find_parent(attrs={"x-data": True})["x-data"]
    plans = json.JSONDecoder().raw_decode(state.split("plans:", 1)[1].lstrip())[0]
    assert plans == {m.value: list(resolve_phases(m)) for m in Mode}
    assert "this.plans[this.mode]" in state
    radios = picker.select('input[type="radio"][required][x-model="mode"]')
    assert [r["value"] for r in radios] == [m.value for m in Mode]
    assert len({r["name"] for r in radios}) == 1 and not picker.select("[checked]")
    assert (
        not picker.has_attr("hx-post")
        and picker.select_one('[type="submit"]')[":disabled"] == "!mode"
    )
    labels = [r.parent.span.span for r in radios]
    assert [label.get_text(strip=True) for label in labels] == [
        "Sync",
        "Prepare",
        "Chunk",
        "Embed",
        "Full",
    ]
    for label, phase in zip(labels[:4], Phase, strict=True):
        assert f"selectedPhases.includes('{phase.value}')" in label[":class"]
    assert ":class" not in labels[-1].attrs
    steps = [
        re.search(r"includes\('([^']+)'\)", li["x-show"])[1]
        for li in confirm.select("ol li")
    ]
    for mode, plan in plans.items():
        assert [step for step in steps if step in plan] == plan
        assert len(confirm.find_all("p", attrs={"x-show": f"mode === '{mode}'"})) == 2
    for form in (picker, confirm):
        assert form.find("button", string=re.compile("Cancel"))["type"] == "button"
    assert confirm.find("button", string=re.compile("Change mode"))["type"] == "button"
    (field,) = confirm.select("[name]")
    assert field["name"] == field[":value"] == "mode" and field["type"] == "hidden"
    assert confirm["hx-post"] == "/ingestion/articles" and confirm["hx-swap"] == "none"
    assert confirm["hx-sync"] == "this:drop" and confirm["hx-ext"] == "job-json"
    assert confirm.select_one('[type="submit"]')[":disabled"] == "pending"
    assert "preventDefault" in confirm["@htmx:before-request"]
    for token in ("application/json", "admin_csrf", "X-CSRF-Token"):
        assert token in confirm["hx-on::config-request"]
    script = next(
        s.text for s in html.select("script") if "function jobResult" in s.text
    )
    assert "JSON.stringify" in script and "Number.isSafeInteger" in script
    assert (
        "dispatch_outcome" in script
        and "job_id" in script
        and "innerHTML" not in script
    )
    assert confirm.select_one('[role="status"] [x-text]') and not confirm.select(
        "[x-html]"
    )
    assert confirm.select_one('a[x-show="result"]')["href"] == URL


@pytest.mark.parametrize("mode", list(Mode))
def test_session_start(dashboard, monkeypatch, mode):
    run, sessions, client, backend = dashboard
    errors = {
        Mode.SYNC_ONLY: ArticleDispatchRejectedError,
        Mode.EMBED_ONLY: ArticleDispatchError,
    }
    dispatch = AsyncMock(
        side_effect=errors[mode]("private broker detail") if mode in errors else None
    )
    monkeypatch.setattr(publication, "dispatch_article_ingestion", dispatch)

    async def verify():
        form = (await page(client)).select_one('dialog[x-ref="confirmation"] form')
        endpoint = form["hx-post"]
        headers = {"HX-Request": "true", "X-CSRF-Token": csrf_token("example")}
        payload = {form.input["name"]: mode.value}
        backend.session_exists.return_value = False
        assert (
            await client.post(endpoint, headers=headers, json=payload)
        ).status_code == 401
        backend.session_exists.return_value = True
        assert (
            await client.post(
                endpoint, headers={"X-CSRF-Token": "invalid"}, json=payload
            )
        ).status_code == 403
        for invalid in ({}, {"mode": "chunk"}):
            assert (
                await client.post(endpoint, headers=headers, json=invalid)
            ).status_code == 422
        dispatch.assert_not_awaited()
        response = await client.post(endpoint, headers=headers, json=payload)
        async with sessions() as session:
            (job,) = (await session.exec(select(IngestionJob))).all()
        assert job.mode == mode and job.status == Status.QUEUED and job.attempts == 0
        if mode in errors:
            assert (
                response.status_code == 503
                and "private broker detail" not in response.text
            )
            detail = response.json()["detail"]
            assert detail["job_id"] == job.id
            assert detail["dispatch_outcome"] == (
                "rejected" if mode == Mode.SYNC_ONLY else "unconfirmed"
            )
        else:
            assert response.status_code == 202 and response.json() == {"job_id": job.id}
        assert (
            await client.post(endpoint, headers=headers, json=payload)
        ).status_code == 409
        dispatch.assert_awaited_once_with(job.id)
        assert f"Job #{job.id}" in (await page(client)).text

    run(verify())


def test_deep_history_and_running_plan(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        async with sessions.begin() as session:
            for key in range(1, 62):
                session.add(
                    IngestionJob(
                        id=key,
                        source_type=SourceType.ARTICLE,
                        page_size=10,
                        mode=Mode.FULL,
                        phase=Phase.CHUNK,
                        status=Status.CANCELLED,
                        created_at=STAMP,
                        finished_at=STAMP,
                        cancelled_at=STAMP,
                    )
                )
            # Creation time wins over the higher IDs of older jobs.
            session.add(
                IngestionJob(
                    id=62,
                    source_type=SourceType.ARTICLE,
                    page_size=10,
                    mode=Mode.FULL,
                    status=Status.RUNNING,
                    phase=Phase.CHUNK,
                    attempts=1,
                    created_at=STAMP,
                    started_at=STAMP,
                    inventory_complete=True,
                )
            )
            session.add(
                IngestionJob(
                    id=63,
                    source_type=SourceType.TAG,
                    page_size=10,
                    mode=Mode.FULL,
                    status=Status.FAILED,
                    phase=Phase.CHUNK,
                    created_at=STAMP - timedelta(days=1),
                )
            )
        html = await page(client, 4)
        assert [li.span.get_text(strip=True) for li in html.select("ol li")] == [
            "Complete",
            "Complete",
            "Current",
            "Pending",
        ]
        assert [link.text for link in html.select("tbody th a")] == ["#2", "#1", "#63"]
        assert html.select_one('#sidebar a[aria-current="page"]')["href"] == URL
        assert html.select_one('#drawer a[aria-current="page"]')["href"] == URL
        assert html.select_one('[rel="prev"]')["href"] == URL + "?page=3"
        assert "cancelled" in html.tbody.text and "failed" in html.tbody.text

    run(verify())


def test_actions_page(dashboard, monkeypatch):
    run, sessions, client, backend = dashboard
    dispatch = AsyncMock()
    monkeypatch.setattr(publication, "dispatch_article_ingestion", dispatch)
    actions = "/diagnostics/actions"
    headers = {"X-CSRF-Token": csrf_token("example")}

    async def verify():
        response = await client.get(actions)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        html = BeautifulSoup(response.text, "html.parser")
        assert len(html.select('[hx-post="/logout"]')) == 2
        assert len(html.select('[aria-labelledby="danger-title"] form[hx-post]')) == 2
        assert {r["value"] for r in html.select('input[name="selection"]')} == {
            m.value for m in Mode
        }
        form = html.select_one('dialog[x-ref="confirmation"] form')
        assert (
            form["hx-post"] == "/ingestion/articles"
            and "X-CSRF-Token" in form["hx-on::config-request"]
        )
        started = await client.post(
            form["hx-post"], headers=headers, json={"mode": "chunk_only"}
        )
        assert started.status_code == 202
        job_id = started.json()["job_id"]
        dispatch.assert_awaited_once_with(job_id)

        busy = BeautifulSoup((await client.get(actions)).text, "html.parser")
        assert busy.select_one(f'a[href="{URL}/{job_id}"]')
        assert (
            len(busy.select('[aria-labelledby="danger-title"] button[disabled]')) == 2
        )
        assert busy.find("button", string="Start ingestion").has_attr("disabled")
        assert not busy.select("form[hx-post]")
        logout = busy.select_one('.card-actions [hx-post="/logout"]')
        assert "X-CSRF-Token" in logout["hx-on::config-request"]
        assert (
            await client.post(logout["hx-post"], headers=headers)
        ).status_code == 204
        backend.revoke_session.assert_awaited_once_with("example")
        client.cookies.clear()
        denied = await client.get(actions, headers={"Authorization": "test-only"})
        assert denied.status_code == 303 and denied.headers["location"] == "/login"

    run(verify())
