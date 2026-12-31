"""Public citations resolve IOQS identity independently of local primary keys."""

import pytest
from bs4 import BeautifulSoup

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
)
from src.articles.tests.dashboard.test_article_indexing import indexed  # noqa: F401
from src.articles.routes.citations import citation_urls
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.core.config.settings import Settings
from src.ingestion.tests.storage.dashboard_examples import Dashboard, STAMP
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401


def test_article_citation_by_upstream_id(dashboard: Dashboard) -> None:
    run, sessions, client, backend = dashboard
    client.cookies.clear()

    async def verify() -> None:
        async with sessions.begin() as db:
            # IOQS 64 is local 17. Local 64 belongs to an unrelated IOQS article.
            for local, upstream in ((17, 64), (64, 99)):
                db.add(
                    Article(
                        id=local,
                        upstream_id=upstream,
                        name=f"مقال {upstream}",
                        cleaned_html=f"<p>نص {upstream}</p>",
                        description="private source",
                        last_ingestion_time=STAMP,
                        indexing_status=ArticleIndexingStatus.CLEANED,
                    )
                )

        response = await client.get("/articles/64")
        assert response.status_code == 200 and "<p>نص 64</p>" in response.text
        assert "مقال 64" in response.text and "مقال 99" not in response.text
        assert "private source" not in response.text
        # Local article 17 links to the original by its upstream ID, 64.
        reader = BeautifulSoup(response.text, "html.parser")
        assert reader.select_one(
            'html[dir="rtl"][lang="ar"] section[data-subject="المقال"][x-data="passageReader()"]'
        )
        assert "نسخ نص المقال" in reader.text and "مشاركة نص المقال" in reader.text
        assert not reader.select_one('input[x-model="highlight"]')
        header = reader.select_one("header nav")
        assert header and header.select_one('a[href="/search"]')
        original = header.select_one('a[href="https://dalalat.org/#/articles/64"]')
        assert original and original["target"] == "_blank"
        assert "noopener" in original["rel"] and "noreferrer" in original["rel"]
        # Both /64 and /0064 resolve to the same canonical upstream link.
        padded = await client.get("/articles/0064")
        assert (
            padded.status_code == 200
            and 'href="https://dalalat.org/#/articles/64"' in padded.text
        )
        for invalid in ("17", "0", "-1", "abc", str(2**63)):
            assert (await client.get(f"/articles/{invalid}")).status_code == 404

        async with sessions.begin() as db:
            article = await db.get(Article, 17)
            assert article
            article.cleaned_html = "<script>unsafe()</script>"

        unavailable = await client.get("/articles/64")
        assert unavailable.status_code == 404
        assert "https://dalalat.org/#/articles/" not in unavailable.text
        assert (
            "private source" not in unavailable.text
            and "unsafe()" not in unavailable.text
        )

        async with sessions.begin() as db:
            article = await db.get(Article, 17)
            assert article
            article.cleaned_html = "<p>نص 64</p>"
            article.deleted_at = STAMP
        removed = await client.get("/articles/64")
        assert removed.status_code == 410
        assert "https://dalalat.org/#/articles/" not in removed.text
        assert "مقال 64" not in removed.text and "نص 64" not in removed.text
        assert "مقال 99" not in removed.text
        backend.session_exists.assert_not_awaited()
        assert (await client.get("/diagnostics/articles/17")).status_code == 303

    run(verify())


def test_exact_chunk_citation(indexed: Dashboard) -> None:
    run, sessions, client, backend = indexed
    client.cookies.clear()
    settings = Settings.model_validate(
        {"_env_file": None, "public_origin": "https://citations.example:8443"}
    )
    links = citation_urls(settings, upstream_id=100, generation_id=73, chunk_id=91)
    assert links.article_url == "https://citations.example:8443/articles/100"
    url = links.chunk_url
    assert url == links.article_url + "/generations/73/chunks/91"

    async def verify() -> None:
        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            chunk = await db.get(DocumentChunk, 91)
            assert article and chunk
            # The first "نور" belongs to the heading. Only the second occurrence is cited.
            article.cleaned_html = (
                '<h2>نور</h2><p onclick="unsafe()">نور   <strong>الحق</strong></p>'
                "<ul><li>هنا فقط</li></ul><script>unsafe()</script>"
            )
            chunk.content = "نور الحق\n\nهنا"
            chunk.start_offset = 5
            chunk.end_offset = 5 + len(chunk.content)

        page = await client.get(url)
        assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
        reader = BeautifulSoup(page.text, "html.parser")
        assert reader.select_one(
            'header nav a[href="https://dalalat.org/#/articles/100"]'
        )
        assert [n.text for n in reader.select(".cited-passage")] == [
            "نور",
            "الحق",
            "هنا",
        ]
        assert reader.select_one("strong .cited-passage") and reader.select_one(
            "li .cited-passage"
        )
        assert not reader.select("h2 .cited-passage")
        assert "فقط" in reader.text and "scrollIntoView" in page.text
        full = await client.get(links.article_url)
        assert full.status_code == 200 and "cited-passage" not in full.text
        assert "unsafe()" not in page.text and "unsafe()" not in full.text
        assert reader.select_one('input[x-model="highlight"]')
        assert len(reader.select('button[aria-label^="حجم الخط"]')) == 5
        for path in (
            url.replace("/100/", "/101/"),
            url.replace("/73/", "/72/"),
            url[:-2] + "95",
            url[:-2] + "96",
            url + "0",
        ):
            assert (await client.get(path)).status_code == 404

        async with sessions.begin() as db:
            chunk = await db.get(DocumentChunk, 91)
            assert chunk
            chunk.start_offset = 0
        assert (await client.get(url)).status_code == 404

        async with sessions.begin() as db:
            generation = await db.get(DocumentGeneration, 73)
            article = await db.get(Article, 1)
            assert generation and article
            generation.status = DocumentGenerationStatus.RETIRED
            # The replacement has the same chunk_index=0, but a different ID and text.
            replacement = await db.get(DocumentGeneration, 72)
            newer = await db.get(DocumentChunk, 92)
            assert replacement and newer and newer.chunk_index == 0
            replacement.status = DocumentGenerationStatus.COMPLETE
            article.active_generation_id = 72
            article.cleaned_html = "<p>نص جديد</p>"
            newer.content = "نص جديد"
            newer.start_offset, newer.end_offset = 0, len(newer.content)
        fresh = citation_urls(settings, upstream_id=100, generation_id=72, chunk_id=92)
        assert fresh.article_url == links.article_url
        current = await client.get(fresh.chunk_url)
        assert current.status_code == 200 and "نص جديد" in current.text
        retired = await client.get(url)
        assert retired.status_code == 410 and "نسخة سابقة" in retired.text
        assert "الحق" not in retired.text and "نص جديد" not in retired.text

        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            assert article
            article.deleted_at = STAMP
        removed = await client.get(fresh.chunk_url)
        assert removed.status_code == 410 and "أُزيل" in removed.text
        assert "نص جديد" not in removed.text
        backend.session_exists.assert_not_awaited()

    run(verify())


def test_public_chunk_before_embedding(indexed: Dashboard) -> None:
    run, sessions, client, backend = indexed
    client.cookies.clear()
    url = "/articles/100/generations/72/chunks/92"

    async def verify() -> None:
        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            chunk = await db.get(DocumentChunk, 92)
            assert article and chunk
            article.active_generation_id = None
            article.indexing_status = ArticleIndexingStatus.CHUNKED
            article.cleaned_html = "<p>نور الحق</p>"
            chunk.content = "نور الحق"
            chunk.start_offset, chunk.end_offset = 0, len(chunk.content)

        page = await client.get(url)
        assert page.status_code == 200
        assert [
            n.text
            for n in BeautifulSoup(page.text, "html.parser").select(".cited-passage")
        ] == ["نور الحق"]
        backend.session_exists.assert_not_awaited()

        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            assert article
            # A pointer to unfinished build 72 cannot turn it into a published citation.
            article.active_generation_id = 72
        incomplete = await client.get(url)
        assert incomplete.status_code == 404 and "نور الحق" not in incomplete.text

        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            assert article
            article.active_generation_id = 73
        assert (await client.get(url)).status_code == 410

        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            generation = await db.get(DocumentGeneration, 72)
            assert article and generation
            article.active_generation_id = None
            generation.status = DocumentGenerationStatus.FAILED
        assert (await client.get(url)).status_code == 404

    run(verify())


def test_citation_url_boundaries() -> None:
    settings = Settings.model_validate(
        {"_env_file": None, "public_origin": "http://127.0.0.1:8123"}
    )
    links = citation_urls(settings, upstream_id=64, generation_id=73, chunk_id=91)
    assert links.article_url == "http://127.0.0.1:8123/articles/64"
    assert links.chunk_url == links.article_url + "/generations/73/chunks/91"
    settings.public_origin = "https://citations.example/"
    maximum = 2**63 - 1
    links = citation_urls(settings, upstream_id=1, generation_id=73, chunk_id=maximum)
    assert (
        links.chunk_url
        == f"https://citations.example/articles/1/generations/73/chunks/{maximum}"
    )
    for upstream, generation, chunk in (
        (0, 73, 91),
        (64, -1, 91),
        (64, 73, 2**63),
        (64, 73, True),
    ):
        with pytest.raises(ValueError, match="Invalid citation ID"):
            citation_urls(
                settings, upstream_id=upstream, generation_id=generation, chunk_id=chunk
            )
    for invalid_origin in (
        "",
        "example.org",
        "https:example.org",
        "ftp://example.org",
        "https://user@example.org",
        "https://example.org/path",
        "https://example.org/?q=1",
        "https://example.org/#fragment",
    ):
        settings.public_origin = invalid_origin
        with pytest.raises(ValueError, match="Invalid APP_PUBLIC_ORIGIN"):
            citation_urls(settings, upstream_id=64, generation_id=73, chunk_id=91)
