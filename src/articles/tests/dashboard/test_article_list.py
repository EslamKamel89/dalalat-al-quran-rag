"""Exercise the protected list through FastAPI with disposable PostgreSQL."""

from datetime import UTC, datetime

import httpx
import pytest
from bs4 import BeautifulSoup
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.tests.dashboard.examples import URL, seed_articles
from src.auth.services.sessions import csrf_token
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel


def test_session_and_navigation(dashboard):
    run, sessions, client, backend = dashboard

    async def verify():
        await seed_articles(sessions, 1)
        sections = {
            URL: "Articles",
            "/diagnostics/ingestion/jobs": "Ingestion jobs",
            "/diagnostics/retrieval/history": "Retrieval history",
            "/diagnostics/actions": "Actions",
        }
        for path, title in sections.items():
            page = BeautifulSoup((await client.get(path)).text, "html.parser")
            assert (
                page.select_one('nav[aria-label="Breadcrumb"] [aria-current]').text
                == title
            )
            assert page.select_one("#page-title").get_text(strip=True) == title
            assert page.select_one(
                'dialog#drawer button[aria-label="Close menu"][autofocus]'
            )
            for selector in ("#sidebar", "#drawer"):
                nav = page.select_one(selector)
                home = nav.select_one('a[href="/"][aria-label="Dalalat al-Quran home"]')
                assert home and home.select_one('img[src$="/static/images/logo.png"]')
                assert not home.has_attr("x-show")
                assert nav.select_one('a[aria-current="page"]')["href"] == path
                assert len(nav.select('a[aria-current="page"]')) == 1
                # Compact mode hides text, so each icon needs an independent name.
                links = nav.select('nav[aria-label="Main navigation"] a')
                assert {a["href"]: a["aria-label"] for a in links} == sections
                assert nav.select_one('a[aria-label="Public site"][href="/"]')
            assert page.select_one('[hx-post="/logout"]')
        response = await client.post(
            "/logout", headers={"X-CSRF-Token": csrf_token("example")}
        )
        assert response.status_code == 204
        backend.revoke_session.assert_awaited_once_with("example")
        client.cookies.clear()
        for headers in (
            {},
            {"Authorization": "test-only"},
            {"Cookie": "admin_session=expired"},
        ):
            backend.session_exists.return_value = False
            response = await client.get(URL, headers=headers)
            assert (
                response.status_code == 303 and response.headers["location"] == "/login"
            )
            assert "عنوان طويل" not in response.text
            response = await client.get(URL, headers={**headers, "HX-Request": "true"})
            assert (
                response.status_code == 401
                and response.headers["HX-Redirect"] == "/login"
            )
            assert "عنوان طويل" not in response.text

    run(verify())


@pytest.mark.parametrize("count", [0, 1, 20, 21])
def test_article_pages(dashboard, count):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, count)
        response = await client.get(URL)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        assert (
            "PRIVATE_HTML" not in response.text and "CLEANED_HTML" not in response.text
        )
        page = BeautifulSoup(response.text, "html.parser")
        assert page.select_one('html[lang="en"][dir="ltr"][data-theme="dalalat"]')
        assert page.h1.get_text(strip=True) == "Articles"
        panel = page.select_one("#article-list")
        controls = panel.select('[role="search"] input, [role="search"] select')
        assert [field["name"] for field in controls] == [
            "q",
            "status",
            "deleted",
            "active",
        ]
        assert "Enabled" not in panel.text and "Disabled" not in panel.text
        assert [dt.text for dt in panel.select("dt")[:4]] == [
            "Total articles",
            "Chunks",
            "Embeddings",
            "Soft deleted",
        ]
        assert {c["id"] for c in controls} == {
            label["for"] for label in panel.select("label")
        }
        assert all(label.get_text(strip=True) for label in panel.select("label"))
        totals = [int(dd.text) for dd in panel.select("dd")]
        assert totals[0] == sum(totals[4:]) == count
        assert totals[1:4] == [0, 0, int(count > 1)]
        if not count:
            assert "No articles yet" in panel.select_one("#articles-empty").text
            assert not panel.select("table, nav")
            return
        table = panel.select_one('[role="region"].overflow-x-auto[tabindex="0"] table')
        assert table is not None and table.caption is not None
        assert table.caption.get_text(strip=True)
        assert [cell.text for cell in table.select('thead th[scope="col"]')] == [
            "Local ID ↓",
            "Upstream ID",
            "Article title",
            "Indexing status",
            "Chunks",
            "Embeddings",
            "Last ingestion time",
            "Deleted At",
            "Details",
        ]
        rows = table.select("tbody tr")
        for row in rows:
            view = row.select_one("td.sticky a.btn")
            identity = row.select_one("td")
            assert identity is not None and view is not None
            assert view.get_text(strip=True) == "View"
            assert view["href"] == f"{URL}/{identity.text}?page=1"
            assert view["aria-label"] == f"View details for article {identity.text}"
        assert [int(row.td.text) for row in rows] == list(
            range(count, max(0, count - 20), -1)
        )
        assert all(row.select_one('th bdi[lang="ar"][dir="rtl"]') for row in rows)
        assert all(len(row.select("td, th")) == 9 for row in rows)
        assert (
            len(rows[0].select_one('th[scope="row"].whitespace-normal').text.strip())
            > 60
        )
        assert (
            panel.select_one('label[for="filter-deleted"]').text == "Soft delete status"
        )
        assert [o.text for o in panel.select('[name="deleted"] option')] == [
            "All",
            "Not soft deleted",
            "Soft deleted",
        ]
        for row in rows:
            cell = row.select("td")[-2]
            if row.td.text == "2":
                assert "Soft deleted" in row.th.text and "UTC" in cell.text
                async with sessions() as session:
                    article = await session.get(Article, 2)
                    assert cell.time["datetime"] == article.deleted_at.isoformat()
            else:
                assert cell.text.strip() == "—" and "Soft deleted" not in row.th.text
        nav = panel.select_one('nav[aria-label="Article pages"]')
        assert nav.select_one('[aria-current="page"]').text == "1"
        if count <= 20:
            assert not nav.select_one('[rel="next"]')
            return
        second = BeautifulSoup(
            (await client.get(URL + nav.select_one('[rel="next"]')["href"])).text,
            "html.parser",
        )
        assert [row.td.text for row in second.select("tbody tr")] == ["1"]
        assert second.select_one('[rel="prev"]')["href"] == "?page=1"
        assert (
            second.select_one('nav[aria-label="Article pages"] [aria-current]').text
            == "2"
        )
        assert [int(dd.text) for dd in second.select("dd")] == totals

    run(verify())


def test_counts_across_generations(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 2)
        async with sessions.begin() as session:
            models = (await session.exec(select(EmbeddingModel))).all()
            # Article 1 has three chunks, two vectors on one chunk and none on the others.
            # Tag 1 shares its numeric ID but contributes nothing to either total.
            for resource, vector_count in (
                (SourceType.ARTICLE, 2),
                (SourceType.ARTICLE, 0),
                (SourceType.ARTICLE, 0),
                (SourceType.TAG, 1),
            ):
                generation = DocumentGeneration(
                    source_id=1,
                    source_type=resource,
                    expected_chunk_count=1,
                    persisted_chunk_count=1,
                    status=DocumentGenerationStatus.BUILDING,
                    created_at=datetime.now(UTC),
                )
                session.add(generation)
                await session.flush()
                chunk = DocumentChunk(
                    generation_id=generation.id,
                    source_type=resource,
                    source_id=1,
                    content="PRIVATE_CHUNK",
                    chunk_index=0,
                )
                if vector_count == 2:
                    article = await session.get(Article, 1)
                    active_id = generation.id
                    article.active_generation_id = active_id
                    generation.status = DocumentGenerationStatus.COMPLETE
                    generation.completed_at = datetime.now(UTC)
                session.add(chunk)
                await session.flush()
                for model in models[:vector_count]:
                    session.add(
                        ChunkEmbedding(
                            chunk_id=chunk.id,
                            embedding_model_id=model.id,
                            embedding=[0.8125] * model.dimensions,
                        )
                    )
        response = await client.get(URL)
        assert "PRIVATE_CHUNK" not in response.text
        detail = await client.get(URL + "/1")
        assert detail.status_code == 200 and "0.8125" not in detail.text
        assert "PRIVATE_CHUNK" not in detail.text and "PRIVATE_HTML" not in detail.text
        assert f"#{active_id}" in detail.text
        page = BeautifulSoup(response.text, "html.parser")
        assert [int(dd.text) for dd in page.select("dd")[:3]] == [2, 3, 2]
        assert [
            [cell.text for cell in row.select("td")[3:5]]
            for row in page.select("tbody tr")
        ] == [
            ["0", "0"],
            ["3", "2"],
        ]
        for active, expected in [("yes", [1, 3, 2]), ("no", [1, 0, 0])]:
            filtered = await client.get(URL, params={"active": active})
            panel = BeautifulSoup(filtered.text, "html.parser")
            assert [int(dd.text) for dd in panel.select("dd")[:3]] == expected

    run(verify())


@pytest.mark.parametrize(
    "params, expected",
    [
        ({"q": "  مقال 2  "}, [3]),
        ({"q": "١٠٣"}, [4]),
        ({"q": "1"}, [2, 1]),  # title contains 1 or local ID equals 1
        ({"q": "10"}, []),  # partial upstream IDs do not match
        ({"q": "%_"}, []),
        ({"q": "9" * 30}, []),
        # Old bookmarks must neither narrow the results nor propagate enabled to links.
        ({"enabled": "unknown"}, [6, 5, 4, 3, 2, 1]),
        ({"enabled": "no"}, [6, 5, 4, 3, 2, 1]),
        ({"enabled": "yes", "deleted": "no"}, [6, 5, 4, 3, 1]),
        ({"q": "عنوان", "status": "cleaned", "deleted": "yes", "active": "no"}, [2]),
        ({"status": "skipped"}, [5]),
        ({"active": "yes"}, []),
    ],
)
def test_filtered_results(dashboard, params, expected):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 6)
        full = await client.get(URL, params=params)
        part = await client.get(URL, params=params, headers={"HX-Request": "true"})
        assert full.status_code == part.status_code == 200
        assert part.headers["cache-control"] == "no-store"
        panel = BeautifulSoup(part.text, "html.parser")
        assert not panel.html and not panel.select_one("#sidebar")
        assert panel.div == BeautifulSoup(full.text, "html.parser").select_one(
            "#article-list"
        )
        assert [int(row.td.text) for row in panel.select("tbody tr")] == expected
        totals = [int(dd.text) for dd in panel.select("dd")]
        assert totals[0] == sum(totals[4:]) == len(expected)
        assert totals[3] == int(2 in expected)
        assert "enabled=" not in part.text and not panel.select('[name="enabled"]')
        assert bool(panel.select_one("#articles-no-match")) == (not expected)
        assert not panel.select_one("#articles-empty")
        assert panel.select_one('[name="q"]')["value"] == params.get("q", "").strip()
        for field in panel.select("select"):
            if field["name"] in params:
                assert (
                    field.select_one("option[selected]")["value"]
                    == params[field["name"]]
                )

    run(verify())


def test_filtered_navigation(dashboard):
    run, sessions, client, backend = dashboard

    async def verify():
        await seed_articles(sessions, 22)
        params = {"q": "عنوان طويل", "deleted": "no", "active": "no"}
        headers = {"HX-Request": "true"}
        first = await client.get(
            URL, params={**params, "enabled": "yes"}, headers=headers
        )
        panel = BeautifulSoup(first.text, "html.parser").div
        assert (
            panel["hx-history"] == "false"
            and panel["hx-sync"] == "#article-list:replace"
        )
        assert panel["hx-target"] == "#article-list" and panel["hx-push-url"] == "true"
        assert panel.select_one("nav")["hx-boost"] == "true"
        link = panel.select_one('[rel="next"]')["href"]
        assert dict(httpx.URL(link).params) == {**params, "page": "2"}
        second = await client.get(URL + link, headers=headers)
        result = BeautifulSoup(second.text, "html.parser").div
        assert [row.td.text for row in result.select("tbody tr")] == ["1"]
        assert result.dd.text == "21"
        assert result.form["action"] == result.form["hx-get"] == URL
        assert result.form.find(attrs={"name": "page"}) is None
        assert result.form.a["href"] == result.form.a["hx-get"] == URL
        restored = await client.get(
            URL + link, headers={**headers, "HX-History-Restore-Request": "true"}
        )
        document = BeautifulSoup(restored.text, "html.parser")
        assert document.html and document.select_one("#article-list") == result
        for invalid, target in [
            ("bad", panel),
            ("0", panel),
            ("-1", panel),
            ("999", result),
        ]:
            response = await client.get(
                URL, params={**params, "page": invalid}, headers=headers
            )
            assert BeautifulSoup(response.text, "html.parser").div == target
        backend.session_exists.return_value = False
        expired = await client.get(URL + link, headers=headers)
        assert expired.status_code == 401 and expired.headers["HX-Redirect"] == "/login"
        assert "عنوان طويل" not in expired.text

    run(verify())
