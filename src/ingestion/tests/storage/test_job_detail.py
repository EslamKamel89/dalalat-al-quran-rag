"""Protected job detail, historical item filters and live PostgreSQL snapshots."""

from urllib.parse import parse_qs, urlsplit

import pytest
from sqlmodel import text
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.articles.services.lifecycle import MirrorAction
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus as Status,
    IngestionPhase,
)
from src.ingestion.repositories import dashboard_detail
from src.ingestion.repositories.dashboard_inventory import (
    JobInventory,
    read_job_inventory,
)
from src.ingestion.tests.storage.dashboard_examples import (
    HX,
    JOBS,
    STAMP,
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


def test_history_links_and_cookie_guard(dashboard: Dashboard) -> None:
    run, sessions, client, backend = dashboard

    async def verify() -> None:
        async with sessions.begin() as db:
            db.add_all([article_job(Status.FAILED, key) for key in range(1, 21)])
            db.add(article_job(Status.QUEUED))
        history = await read_page(client, JOBS + "?page=2")
        for number in (1, 2):
            listing = history if number == 2 else await read_page(client, JOBS)
            for row in listing.select("tbody tr"):
                identity = element(row, "th a")
                view = element(row, "td a.btn")
                assert view.get_text(strip=True) == "View"
                assert view["aria-label"] == f"View job {identity.text}"
                assert (
                    view["href"]
                    == identity["href"]
                    == f"{JOBS}/{identity.text[1:]}?page={number}"
                )
        for selector, key in [("tbody td a.btn", 1), ("h3 a", 42)]:
            link = attribute(element(history, selector), "href")
            assert link == f"{JOBS}/{key}?page=2"
            detail = await read_page(client, link)
            assert element(detail, "h1").get_text(strip=True) == f"Job #{key}"
            crumb = element(detail, 'nav[aria-label="Breadcrumb"]')
            assert element(crumb, "a")["href"] == JOBS
            assert element(crumb, '[aria-current="page"]').text == f"Job #{key}"
            assert detail.select_one(f'a[href="{JOBS}?page=2"]')
        restored = await client.get(
            JOBS + "/42?page=2", headers={**HX, "HX-History-Restore-Request": "true"}
        )
        assert "<html" in restored.text and "Back to jobs" in restored.text
        for suffix in ("", "/progress"):
            for bad in ("-1", "0", "missing", "999", str(2**63), "1" * 100):
                response = await client.get(f"{JOBS}/{bad}{suffix}")
                assert response.status_code == 404 and response.text == "Job not found."
                assert response.headers["cache-control"] == "no-store"
        backend.session_exists.return_value = False
        for path in ("/42", "/42/progress", "/999/progress"):
            denied = await client.get(JOBS + path, headers=HX)
            assert (
                denied.status_code == 401 and denied.headers["hx-redirect"] == "/login"
            )
            assert denied.headers["cache-control"] == "no-store"
        client.cookies.clear()
        for path in ("/42", "/42/progress"):
            denied = await client.get(
                JOBS + path, headers={"Authorization": "test-only"}
            )
            assert denied.status_code == 303 and denied.headers["location"] == "/login"

    run(verify())


def test_committed_page_and_items_share_one_snapshot(
    dashboard: Dashboard, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, sessions, client, _ = dashboard

    async def commit_during_read(
        session: AsyncSession, job: IngestionJob
    ) -> JobInventory:
        assert await session.scalar(text("SHOW transaction_read_only")) == "on"
        assert (
            await session.scalar(text("SHOW transaction_isolation"))
            == "repeatable read"
        )
        # Another session commits page one between the job read and its item count.
        async with sessions.begin() as writer:
            saved = await writer.get(IngestionJob, 42)
            assert saved is not None
            saved.next_page = saved.expected_total = 2
            writer.add(
                IngestionJobItem(
                    job_id=42,
                    source_type=SourceType.ARTICLE,
                    upstream_id=701,
                    source_id=11,
                    action=MirrorAction.UPDATE,
                    title="committed page",
                )
            )
        return await read_job_inventory(session, job)

    async def verify() -> None:
        async with sessions.begin() as db:
            job = article_job(Status.RUNNING)
            job.phase = IngestionPhase.SYNCHRONIZE
            job.page_size = 1
            db.add(job)
        with monkeypatch.context() as patch:
            patch.setattr(dashboard_detail, "read_job_inventory", commit_during_read)
            first = await read_page(client, JOBS + "/42")
        assert "0 job items" in first.text and "committed page" not in first.text
        refresh = element(first, "#job-refresh")
        trigger = attribute(refresh, "hx-trigger")
        assert (
            "every 30s" in trigger
            and "!document.hidden" in trigger
            and "document.hasFocus()" in trigger
        )
        assert refresh["hx-sync"] == "#job-detail:drop"
        assert element(first, "#items")["hx-sync"] == "#job-detail:replace"
        second = await read_page(client, attribute(refresh, "hx-get"), fragment=True)
        assert "1 of 2 observed" in second.text and "50% coverage" in second.text
        assert "committed page" in second.text
        for target in attribute(refresh, "hx-select-oob").split(","):
            selector = target.strip().split(":")[0]
            for html in (first, second):
                assert len(html.select(selector)) == 1
                assert not element(html, selector).select(
                    "input,select,form,dialog,button"
                )

    run(verify())


def test_filtered_items_preserve_job_totals_and_pagination(
    dashboard: Dashboard,
) -> None:
    run, sessions, client, _ = dashboard

    async def verify() -> None:
        async with sessions.begin() as db:
            job = article_job(Status.RUNNING)
            job.expected_total = 24
            db.add_all([job, article_job(Status.FAILED, 43)])
            await db.flush()
            for key in reversed(range(1, 22)):
                db.add(
                    IngestionJobItem(
                        job_id=42,
                        source_type=SourceType.ARTICLE,
                        upstream_id=key,
                        source_id=key,
                        action=MirrorAction.UPDATE,
                        failed=True,
                        failed_phase=IngestionPhase.CHUNK,
                        title="<script>عنوان</script>" if key == 1 else f"saved-{key}",
                    )
                )
            db.add_all(
                [
                    IngestionJobItem(
                        job_id=42,
                        source_type=SourceType.ARTICLE,
                        upstream_id=22,
                        source_id=22,
                        is_missing=True,
                        snapshot_ingested_at=STAMP,
                        title="missing",
                    ),
                    IngestionJobItem(
                        job_id=42,
                        source_type=SourceType.ARTICLE,
                        upstream_id=23,
                        source_id=23,
                        local_only=True,
                        failed=True,
                        failed_phase=IngestionPhase.EMBED,
                        incompatible_generation_id=154,
                        title="local",
                    ),
                    IngestionJobItem(
                        job_id=42,
                        source_type=SourceType.ARTICLE,
                        upstream_id=24,
                        failed=True,
                        title="failed write",
                    ),
                ]
            )
            for key, resource in [(42, SourceType.TAG), (43, SourceType.ARTICLE)]:
                db.add(
                    IngestionJobItem(
                        job_id=key,
                        source_type=resource,
                        upstream_id=1,
                        failed=True,
                        title="unrelated",
                    )
                )
        path = JOBS + "/42"
        first = await read_page(client, path + "?page=2&kind=failed&failed_phase=chunk")
        assert "22 of 24 observed" in first.text and "23 failed" in first.text
        assert "Unknown phase 1" in first.text and "unrelated" not in first.text
        rows = element(first, "#item-results")
        assert len(rows.select("li")) == 20 and not rows.select("script")
        assert (
            element(rows, 'h3[dir="rtl"][lang="ar"]').text == "<script>عنوان</script>"
        )
        last = await read_page(
            client, attribute(element(first, "#items-next"), "href"), fragment=True
        )
        poll = attribute(element(last, "#job-refresh"), "hx-get")
        assert parse_qs(urlsplit(poll).query) == {
            "page": ["2"],
            "item_page": ["2"],
            "kind": ["failed"],
            "failed_phase": ["chunk"],
        }
        live = await read_page(client, poll, fragment=True)
        assert (
            "21–21 of 21" in live.text
            and "saved-21" in live.text
            and "saved-20" not in live.text
        )
        for query, expected in [
            ("kind=missing", "02 Jan 2026, 03:04:05 UTC"),
            ("kind=local_only&failed_phase=embed", "generation #154"),
            ("upstream_id=24", "Local ID unavailable"),
            ("upstream_id=200", "No items match"),
        ]:
            page = await read_page(client, f"{path}?{query}", fragment=True)
            assert (
                expected in element(page, "#item-results").text
                and "23 failed" in page.text
            )
        for query in (
            "kind=unknown",
            "failed_phase=bad",
            "upstream_id=0",
            f"upstream_id={2**63}",
        ):
            invalid = await read_page(client, f"{path}?{query}", fragment=True)
            assert invalid.select_one("#items [role=alert]") and not invalid.select(
                "#item-results li"
            )
        # A bad lookup must stay empty on the next poll, even with 24 saved rows.
        bad = await read_page(client, path + "?upstream_id=0")
        retry = await read_page(
            client, attribute(element(bad, "#job-refresh"), "hx-get"), fragment=True
        )
        assert retry.select_one("#items [role=alert]") and not retry.select(
            "#item-results li"
        )

        # Item 23 failed during Embed. An exact ID must still satisfy both other filters.
        for phase, matches in (("embed", 1), ("chunk", 0)):
            query = f"page=2&kind=local_only&failed_phase={phase}&upstream_id=23"
            filtered = await read_page(client, f"{path}?{query}&item_page=999")
            manual = attribute(
                element(filtered, "nav[aria-label='Job navigation'] a:last-child"),
                "href",
            )
            timed = attribute(element(filtered, "#job-refresh"), "hx-get")
            for target in (manual, timed):
                assert parse_qs(urlsplit(target).query) == parse_qs(
                    query + "&item_page=1"
                )
                refreshed = await read_page(client, target, fragment=target == timed)
                assert len(refreshed.select("#item-results li")) == matches
                assert "23 failed" in refreshed.text
        async with sessions.begin() as db:
            finished = await db.get(IngestionJob, 42)
            assert finished
            finished.status = Status.COMPLETED
            finished.finished_at = STAMP
        final = await read_page(client, poll, fragment=True)
        assert "completed with item failures" in final.text and not final.select(
            "#job-refresh[hx-get]"
        )
        assert element(final, "#replace-reason")["x-init"] == "canReplace = false"

    run(verify())
