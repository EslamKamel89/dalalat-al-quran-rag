"""Verify historical observations independently of the current article."""

from datetime import UTC, datetime, timedelta

import httpx
from bs4 import BeautifulSoup

from src.articles.models.storage import SourceType
from src.articles.services.lifecycle import MirrorAction
from src.articles.tests.dashboard.examples import URL, seed_articles
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)

HISTORY = URL + "/1?tab=history"
HX = {"HX-Request": "true"}
START = datetime(2026, 2, 1, 9, tzinfo=UTC)


async def record(
    session,
    number,
    *,
    created=START,
    resource=SourceType.ARTICLE,
    status=IngestionJobStatus.COMPLETED,
    **values,
):
    local = values.get("local_only")
    job = IngestionJob(
        id=number,
        source_type=resource,
        created_at=created,
        started_at=created,
        finished_at=created + timedelta(minutes=1),
        page_size=20,
        attempts=1,
        mode=IngestionMode.EMBED_ONLY if local else IngestionMode.FULL,
        phase=IngestionPhase.EMBED,
        status=status,
    )
    session.add(job)
    await session.flush()
    fields = {
        "source_type": SourceType.ARTICLE,
        "source_id": 1,
        "upstream_id": 100,
        "title": f"قديم {number}",
        "action": MirrorAction.UPDATE,
    }
    session.add(IngestionJobItem(job_id=number, **{**fields, **values}))


def test_history_evidence(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 1)
        async with sessions.begin() as session:
            await record(
                session,
                1,
                title="<script>قديم</script>",
                failed=True,
                failed_phase=IngestionPhase.CHUNK,
                incompatible_generation_id=73,
            )
            await record(session, 2, local_only=True, action=None)
            await record(
                session,
                3,
                is_missing=True,
                action=None,
                snapshot_ingested_at=START,
                snapshot_deleted_at=START,
            )
            await record(
                session, 4, failed=True, action=None, status=IngestionJobStatus.FAILED
            )
            await record(session, 5, status=IngestionJobStatus.FAILED)
        response = await client.get(HISTORY)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        page = BeautifulSoup(response.text, "html.parser")
        assert "عنوان طويل" in page.select_one("#article-title").text
        panel = page.select_one("#article-panel")
        assert panel.select_one('#tab-history[aria-current="page"]')
        assert not panel.select("tbody a, script")
        assert "عنوان طويل" not in panel.text and "PRIVATE_HTML" not in page.text
        rows = {int(row.th.text): row for row in panel.select("tbody tr")}
        assert list(rows) == [5, 4, 3, 2, 1]
        assert (
            rows[1].td.select_one('bdi[lang="ar"][dir="rtl"]').text
            == "<script>قديم</script>"
        )
        assert (
            "completed" in rows[1].text
            and "update" in rows[1].text
            and "chunk" in rows[1].text
        )
        assert rows[1].time["datetime"] == START.isoformat()
        assert str(START + timedelta(minutes=1)) in rows[1].details.text
        assert rows[1].select("dd")[-1].text == "73"
        assert "Local only" in rows[2].text and "embed_only" in rows[2].text
        assert "Missing from inventory" in rows[3].text
        assert [d.text for d in rows[3].select("dd")[-3:-1]] == [str(START)] * 2
        assert rows[4].select("td")[3].text.strip() == "Not recorded"
        assert "Unknown phase" in rows[4].text
        assert "failed" in rows[5].text and "No failure recorded" in rows[5].text

    run(verify())


def test_history_requires_both_identities_and_resources(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 2)
        async with sessions.begin() as session:
            # Upstream 100 previously belonged to deleted article 17.
            await record(session, 1, source_id=17)
            await record(session, 2, source_id=None, action=None, failed=True)
            await record(session, 3, upstream_id=101)
            await record(session, 4, resource=SourceType.TAG)
            await record(session, 5, source_type=SourceType.TAG)
            await record(
                session, 6, resource=SourceType.TAG, source_type=SourceType.TAG
            )
        response = await client.get(HISTORY, headers=HX)
        assert response.status_code == 200 and "No records match" in response.text
        assert "قديم" not in response.text and "The upstream ID alone" in response.text
        async with sessions.begin() as session:
            await record(session, 7)
        panel = BeautifulSoup(
            (await client.get(HISTORY, headers=HX)).text, "html.parser"
        )
        assert [row.th.text for row in panel.select("tbody tr")] == ["7"]

    run(verify())


def test_history_pagination_and_return(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 22)
        async with sessions.begin() as session:
            # Job 1 is newest despite its smaller ID. The other 20 share one time.
            await record(session, 1, created=START + timedelta(days=1))
            for number in range(2, 22):
                await record(session, number)
        params = {"q": "عنوان طويل", "deleted": "no", "page": "2"}
        detail = await client.get(URL + "/1", params=params)
        target = BeautifulSoup(detail.text, "html.parser").select_one("#tab-history")[
            "href"
        ]
        first = await client.get(target, headers=HX)
        panel = BeautifulSoup(first.text, "html.parser")
        assert not panel.html and first.headers["cache-control"] == "no-store"
        assert [int(row.th.text) for row in panel.select("tbody tr")] == [
            1,
            *range(21, 2, -1),
        ]
        assert not panel.select_one('[rel="prev"]')
        link = panel.select_one('[rel="next"]')["href"]
        assert dict(httpx.URL(link).params) == {**params, "tab": "history", "part": "2"}
        second = BeautifulSoup((await client.get(link, headers=HX)).text, "html.parser")
        assert [row.th.text for row in second.select("tbody tr")] == ["2"]
        assert not second.select_one('[rel="next"]')
        previous = second.select_one('[rel="prev"]')["href"]
        assert (await client.get(previous, headers=HX)).text == first.text
        restored = await client.get(
            link, headers={**HX, "HX-History-Restore-Request": "true"}
        )
        page = BeautifulSoup(restored.text, "html.parser")
        assert page.select_one("#article-panel") == second.div
        back = page.select_one("#article-detail header a")["href"]
        assert httpx.URL(back).path == URL and dict(httpx.URL(back).params) == params
        results = BeautifulSoup((await client.get(back)).text, "html.parser")
        assert results.tbody.td.text == "1"
        for part in ("0", "-1", "3", "bad", str(2**63 - 1)):
            assert (
                await client.get(HISTORY + "&part=" + part, headers=HX)
            ).status_code == 404

    run(verify())
