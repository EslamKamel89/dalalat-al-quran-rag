"""Exercise private article navigation and lazy source requests."""

import re
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import text
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.services.lifecycle import MirrorAction
from src.articles.tests.dashboard.examples import URL, seed_articles
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionPhase,
)
from src.ingestion.services import publication
from src.embeddings.clients.embeddings import EmbeddingAdapter
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel

DETAIL = URL + "/1"
HX = {"HX-Request": "true"}


def test_detail_header_and_tabs(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 2)
        response = await client.get(DETAIL)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        assert (
            "PRIVATE_HTML" not in response.text and "CLEANED_HTML" not in response.text
        )
        page = BeautifulSoup(response.text, "html.parser")
        assert page.select_one('html[lang="en"][dir="ltr"][data-theme="dalalat"]')
        assert page.select_one('#sidebar a[aria-current="page"]')["href"] == URL
        article = page.select_one("#article-detail")
        assert article.header.h2["id"] == article["aria-labelledby"]
        assert article.select_one('h2[lang="ar"][dir="rtl"]')
        assert [a.text for a in article.nav.select("a")] == [
            "Overview",
            "Original HTML",
            "Cleaned HTML",
            "Passages",
            "Generations",
            "Ingestion history",
        ]
        assert article.header.h2.text.startswith("مقال 0")
        assert [b.text for b in article.header.select("b")] == ["1", "100"]
        assert "Enabled status unknown" in article.header.text
        assert "Not set" in article.section.text and "None" in article.section.text
        assert article.nav["hx-target"] == "#article-panel"
        assert article.nav.select_one('[aria-current="page"]')["id"] == "tab-overview"
        assert not article.nav.select("button[disabled]")
        assert [a["id"] for a in article.nav.select("a[href]")] == [
            "tab-overview",
            "tab-original",
            "tab-cleaned",
            "tab-passages",
            "tab-generations",
            "tab-history",
        ]
        async with sessions.begin() as session:
            other = await session.get(Article, 2)
            other.seq, other.series, other.parent = 0, 17, 29
            other.updated_at = other.created_at = other.last_ingestion_time
            stamp = str(other.last_ingestion_time)
        other = BeautifulSoup((await client.get(URL + "/2")).text, "html.parser")
        values = {
            dt.text: dt.find_next_sibling("dd").text
            for dt in other.select("#article-panel dt")
        }
        assert [values[key] for key in ("Seq", "Series", "Parent")] == ["0", "17", "29"]
        assert values["Enabled"] == "Disabled" and values["Deleted at"] == stamp
        assert (
            values["Created at"]
            == values["Updated at"]
            == values["Last ingestion time"]
            == stamp
        )

    run(verify())


def test_detail_navigation(dashboard):
    run, sessions, client, _ = dashboard

    async def verify():
        await seed_articles(sessions, 22)
        # A malformed bookmark produces the same normalized links on both screens.
        query = {
            "page": "9" * 20,
            "q": "  عنوان طويل  ",
            "deleted": "bad",
            "active": "bad",
            "status": "invalid",
        }
        listing = await client.get(URL, params=query, headers=HX)
        detail = await client.get(DETAIL, params=query)
        assert listing.status_code == detail.status_code == 200
        for response, selector in (
            (listing, "tbody a"),
            (detail, "#article-detail header a"),
        ):
            href = BeautifulSoup(response.text, "html.parser").select_one(selector)[
                "href"
            ]
            assert dict(httpx.URL(href).params) == {"q": "عنوان طويل", "page": "1"}

        params = {"q": "عنوان طويل", "deleted": "no", "active": "no", "page": "2"}
        listing = BeautifulSoup(
            (await client.get(URL, params=params, headers=HX)).text, "html.parser"
        )
        link = listing.select_one("tbody a")["href"]
        assert httpx.URL(link).path == DETAIL
        detail = await client.get(link + "&next=//evil.test&status=invalid&enabled=yes")
        page = BeautifulSoup(detail.text, "html.parser")
        back = page.select_one("#article-detail header a")["href"]
        assert back.startswith(URL + "?") and dict(httpx.URL(back).params) == params
        assert (
            BeautifulSoup((await client.get(back)).text, "html.parser").tbody
            == listing.tbody
        )
        async with sessions.begin() as session:
            article = await session.get(Article, 1)
            article.description = "<script>alert(1)</script>"
        for key, expected in (
            ("original", "<script>alert(1)</script>"),
            ("cleaned", "CLEANED_HTML"),
            ("overview", None),
        ):
            target = page.select_one("#tab-" + key)["href"]
            response = await client.get(target, headers=HX)
            assert response.headers["cache-control"] == "no-store"
            panel = BeautifulSoup(response.text, "html.parser")
            assert not panel.html and not panel.header and not panel.script
            assert (
                panel.section["aria-labelledby"]
                == panel.select_one("[aria-current]")["id"]
                == "tab-" + key
            )
            assert (panel.code.text if panel.code else None) == expected
            restored = await client.get(
                target, headers={**HX, "HX-History-Restore-Request": "true"}
            )
            page = BeautifulSoup(restored.text, "html.parser")
            assert page.select_one("#article-detail header a")["href"] == back
            assert page.select_one("#article-panel") == panel.div

    run(verify())


def test_missing_and_protected_details(dashboard):
    run, sessions, client, backend = dashboard

    async def verify():
        await seed_articles(sessions, 1)
        for suffix in (
            "/100",
            "/-1",
            "/future",
            "/9223372036854775808",
            "/1?tab=unknown",
        ):
            for headers in ({}, HX):
                assert (
                    await client.get(URL + suffix, headers=headers)
                ).status_code == 404
        async with sessions.begin() as session:
            article = await session.get(Article, 1)
            article.description, article.cleaned_html = None, ""
        for tab, message in (
            ("original", "No HTML available"),
            ("cleaned", "Empty HTML"),
        ):
            response = await client.get(DETAIL, params={"tab": tab}, headers=HX)
            assert message in response.text
        client.cookies.clear()
        backend.session_exists.return_value = False
        for auth in (
            {},
            {"Authorization": "test-only"},
            {"Cookie": "admin_session=expired"},
        ):
            for tab in (
                "overview",
                "original",
                "cleaned",
                "comparison",
                "passages",
                "generations",
                "history",
            ):
                for headers in ({}, HX):
                    response = await client.get(
                        DETAIL, params={"tab": tab}, headers={**auth, **headers}
                    )
                    assert response.status_code == (401 if headers else 303)
                    assert (
                        response.headers["HX-Redirect" if headers else "location"]
                        == "/login"
                    )
                    assert not any(
                        value in response.text
                        for value in ("عنوان طويل", "PRIVATE_HTML", "CLEANED_HTML")
                    )

    run(verify())


async def seed_linked_article(sessions):
    # Excluding deleted article 2 leaves article 1 alone on the second page.
    await seed_articles(sessions, 22)
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        article = await session.get(Article, 1)
        article.description = '<p class="intro">نص المقال</p>'
        article.cleaned_html = "<p>نص المقال</p>"
        article.indexing_status = ArticleIndexingStatus.INDEXED
        model = (
            await session.exec(
                select(EmbeddingModel).where(
                    EmbeddingModel.configuration_key == "openai-large-v1"
                )
            )
        ).one()
        generation = DocumentGeneration(
            source_type=SourceType.ARTICLE,
            source_id=1,
            embedding_model_id=model.id,
            expected_chunk_count=1,
            persisted_chunk_count=1,
            status=DocumentGenerationStatus.COMPLETE,
            created_at=now,
            completed_at=now,
        )
        job = IngestionJob(
            source_type=SourceType.ARTICLE,
            phase=IngestionPhase.EMBED,
            embedding_model_id=model.id,
            status=IngestionJobStatus.COMPLETED,
            page_size=20,
            attempts=1,
            created_at=now,
            started_at=now,
            finished_at=now,
        )
        session.add_all([generation, job])
        await session.flush()
        article.active_generation_id = generation.id
        chunk = DocumentChunk(
            source_type=SourceType.ARTICLE,
            source_id=1,
            generation_id=generation.id,
            chunk_index=0,
            content="نص المقال",
        )
        session.add(chunk)
        await session.flush()
        session.add(
            ChunkEmbedding(
                chunk_id=chunk.id,
                embedding_model_id=model.id,
                embedding=[0.8125] * model.dimensions,
            )
        )
        session.add(
            IngestionJobItem(
                job_id=job.id,
                source_type=SourceType.ARTICLE,
                source_id=1,
                upstream_id=article.upstream_id,
                title="عنوان سابق",
                action=MirrorAction.INSERT,
            )
        )


async def stored_records(sessions):
    # Compare complete persisted rows, including pgvector values, in fresh sessions.
    snapshot = {}
    async with sessions() as session:
        for table in (
            "articles",
            "document_generations",
            "document_chunks",
            "chunk_embeddings",
            "embedding_models",
            "ingestion_jobs",
            "ingestion_job_items",
        ):
            rows = await session.exec(
                text(f"SELECT row_to_json(t)::text FROM {table} t ORDER BY 1")
            )
            snapshot[table] = rows.scalars().all()
            assert snapshot[table]
    return snapshot


def test_read_only_dashboard_round_trip(dashboard, monkeypatch):
    run, sessions, client, _ = dashboard
    publish, embed, external = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(publication, "dispatch_article_ingestion", publish)
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", embed)
    # In-process ASGI requests still work. Any outbound HTTP transport is a failure.
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", external)

    async def visit(url, **kwargs):
        response = await client.get(url, **kwargs)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        page = BeautifulSoup(response.text, "html.parser")
        # Arabic belongs to stored content, never to dashboard controls or labels.
        for node in page.select(
            "button, label, dt, summary, [aria-label], [placeholder]"
        ):
            labels = [node.get("aria-label", ""), node.get("placeholder", "")]
            if node.name in {"button", "label", "dt", "summary"}:
                labels.append(node.text)
            assert not re.search(r"[\u0600-\u06ff]", " ".join(labels))
        return page

    async def verify():
        await seed_linked_article(sessions)
        before = await stored_records(sessions)
        listing = await visit(URL)
        first = await visit(
            listing.select_one('[role="search"]')["action"],
            headers=HX,
            params={"q": "عنوان طويل", "deleted": "no"},
        )
        second = await visit(URL + first.select_one('[rel="next"]')["href"], headers=HX)
        assert [row.td.text for row in second.select("tbody tr")] == ["1"]
        detail = await visit(second.select_one("tbody a")["href"])
        header = detail.select_one("#article-detail header")
        assert header.h2.text.strip() == second.select_one("tbody th bdi").text.strip()
        panel = detail.select_one("#article-panel")
        for key in (
            "original",
            "cleaned",
            "passages",
            "generations",
            "history",
            "overview",
        ):
            link = panel.select_one("#tab-" + key)
            assert link.get_text(strip=True)
            panel = await visit(link["href"], headers=HX)
            assert not panel.html and panel.section["aria-labelledby"] == link["id"]
            assert panel.select_one('[aria-current="page"]')["id"] == link["id"]
            assert "0.8125" not in panel.text
            if key == "generations":
                assert not panel.select("[id^=chunk-], summary[hx-get]")
                panel = await visit(
                    panel.select_one("[id^=generation-] a")["href"], headers=HX
                )
                assert panel.select_one("#tab-generations[aria-current]")
                assert "0.8125" not in panel.text
                preview = await visit(
                    panel.select_one("button[hx-get]")["hx-get"], headers=HX
                )
                assert preview.select_one("[data-input]").text.endswith("\n\nنص المقال")
                summary = panel.select_one("[id^=chunk-] details summary[hx-get]")
                assert summary.text.strip() and panel.select_one(summary["hx-target"])
                vector = await visit(summary["hx-get"], headers=HX)
                assert "0.8125" in vector.pre.text and vector.pre["aria-label"]
                assert "overflow-auto" in vector.pre["class"]
            if key == "history":
                assert "عنوان سابق" in panel.tbody.text
                assert panel.select_one('[role="region"].overflow-x-auto table caption')
        returned = await visit(header.a["href"])
        assert returned.select_one("#article-list") == second.div
        assert await stored_records(sessions) == before
        for call in (publish, embed, external):
            call.assert_not_called()

    run(verify())
