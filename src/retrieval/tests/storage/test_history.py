"""Private retrieval history on disposable PostgreSQL."""

from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, delete, select

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
)
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.articles.tests.dashboard.test_article_indexing import indexed  # noqa: F401
from src.embeddings.models.embeddings import ChunkEmbedding
from src.ingestion.tests.storage.dashboard_examples import (
    HX,
    STAMP,
    Dashboard,
    attribute,
    element,
    read_page,
)
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.retrieval.models.history import RetrievalRecord
from src.retrieval.repositories.history import current_passages

URL = "/diagnostics/retrieval/history"


def test_history_access(dashboard: Dashboard) -> None:
    run, _, client, backend = dashboard

    async def verify() -> None:
        page = await read_page(client, URL)
        assert "No saved requests" in page.text
        for menu in ("#sidebar", "#drawer"):
            assert (
                attribute(element(page, menu + ' a[aria-current="page"]'), "href")
                == URL
            )
        for key in ("0", "-1", "42", "abc", "9" * 30):
            missing = await client.get(f"{URL}/{key}")
            assert (
                missing.status_code == 404
                and missing.headers["cache-control"] == "no-store"
            )
        backend.session_exists.side_effect = OSError("private fixture detail")
        for path in (URL, URL + "/42"):
            unavailable = await client.get(path, headers=HX)
            assert (
                unavailable.status_code == 503
                and "private fixture detail" not in unavailable.text
            )
        backend.session_exists.side_effect = None
        backend.session_exists.return_value = False
        for path in (URL, URL + "/42"):
            expired = await client.get(path, headers=HX)
            assert (
                expired.status_code == 401
                and expired.headers["HX-Redirect"] == "/login"
            )
        client.cookies.clear()
        for path in (URL, URL + "/42"):
            denied = await client.get(path, headers={"Authorization": "test-only"})
            assert denied.status_code == 303 and denied.headers["location"] == "/login"

    run(verify())


def test_history_pages_and_cleanup(dashboard: Dashboard) -> None:
    run, sessions, client, _ = dashboard

    async def verify() -> None:
        async with sessions.begin() as db:
            for number in range(1, 22):
                db.add(
                    RetrievalRecord(
                        id=number,
                        created_at=STAMP if number < 21 else STAMP - timedelta(days=1),
                        channel="api" if number < 21 else "public",
                        question=f"Question {number}",
                        outcome="empty" if number < 21 else "failed",
                    )
                )
        first = await read_page(client, URL + "?page=invalid")
        assert len(first.select("tbody tr")) == 20
        assert element(first, "tbody th").text.strip() == "#20"
        assert "API" in first.text and "Empty" in first.text
        assert "No matching passages" in (await read_page(client, URL + "/20")).text
        path = attribute(element(first, 'a[rel="next"]'), "href")
        last = await read_page(client, path, fragment=True)
        assert "Public search" in last.text and "Failed" in last.text
        assert "Question 21" in last.text and len(last.select("tbody tr")) == 1
        restored = await client.get(
            path, headers={**HX, "HX-History-Restore-Request": "true"}
        )
        assert "<html" in restored.text
        detail = await read_page(client, attribute(element(last, "tbody th a"), "href"))
        assert "Retrieval failed" in detail.text and f"{URL}?page=2" in str(detail)
        # A manual UTC cutoff removes only the older request.
        async with sessions.begin() as db:
            await db.exec(
                delete(RetrievalRecord).where(col(RetrievalRecord.created_at) < STAMP)
            )
        assert (await client.get(URL + "/21")).status_code == 404
        assert len((await read_page(client, path)).select("tbody tr")) == 20

    run(verify())


def test_saved_ranking_and_current_passages(indexed: Dashboard) -> None:
    run, sessions, client, _ = indexed

    async def verify() -> None:
        async with sessions.begin() as db:
            # A saved tag match cannot resolve through the article reader, even for a live ID.
            assert (
                await current_passages(
                    db, [{"source_type": "tag", "chunk_id": 91, "score": 0.9}]
                )
                == {}
            )
            # 92 is inactive, 95 is a tag, 96 has the wrong owner and 999 is missing.
            db.add(
                RetrievalRecord(
                    id=42,
                    question="<script>private()</script>",
                    channel="mcp",
                    outcome="success",
                    matches=[
                        {"chunk_id": key, "score": i / 10}
                        for i, key in enumerate((91, 90, 92, 95, 96, 999))
                    ],
                )
            )
        page = await read_page(client, URL + "/42")
        assert "MCP" in page.text and "<script>private()</script>" not in str(page)
        assert "private()" in page.text and "<b>للاستشهاد</b>" in page.text
        rows = page.select("ol li")
        assert (
            len(rows) == 6
            and "Chunk #91" in rows[0].text
            and "Score 0.1" in rows[1].text
        )
        assert page.text.count("Current passage unavailable") == 4
        # Keep the same active ID while each independent visibility condition changes.
        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            assert article
            article.deleted_at = STAMP
        hidden = await read_page(client, URL + "/42")
        assert hidden.text.count("Current passage unavailable") == 6
        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            generation = await db.get(DocumentGeneration, 73)
            assert article and generation
            article.deleted_at = None
            generation.status = DocumentGenerationStatus.RETIRED
        retired = await read_page(client, URL + "/42")
        assert retired.text.count("Current passage unavailable") == 6
        async with sessions.begin() as db:
            generation = await db.get(DocumentGeneration, 73)
            assert generation
            generation.status = DocumentGenerationStatus.COMPLETE
        async with sessions.begin() as db:
            article = await db.get(Article, 1)
            assert article
            article.name = "عنوان جديد"
            await db.exec(
                delete(ChunkEmbedding).where(col(ChunkEmbedding.chunk_id) == 90)
            )
            await db.exec(delete(DocumentChunk).where(col(DocumentChunk.id) == 90))
        changed = await read_page(client, URL + "/42")
        assert "عنوان جديد" in changed.text
        assert "Chunk #90" in changed.text and "text-90" not in changed.text
        assert changed.text.count("Current passage unavailable") == 5
        async with sessions() as db:
            assert await db.get(DocumentChunk, 90) is None
            saved = await db.get(RetrievalRecord, 42)
            assert saved and saved.matches[1] == {"chunk_id": 90, "score": 0.1}

    run(verify())


def test_history_constraints(dashboard: Dashboard) -> None:
    run, sessions, _, _ = dashboard

    async def verify() -> None:
        # Each invalid row must fail independently at the PostgreSQL boundary.
        for channel, outcome, has_match in (
            ("unknown", "empty", False),
            ("api", "unknown", False),
            ("public", "success", False),
            ("mcp", "empty", True),
            ("api", "failed", True),
        ):
            with pytest.raises(IntegrityError):
                async with sessions.begin() as db:
                    db.add(
                        RetrievalRecord(
                            channel=channel,
                            outcome=outcome,
                            question="لماذا؟",
                            matches=(
                                [{"chunk_id": 91, "score": 0.214}] if has_match else []
                            ),
                        )
                    )

    run(verify())


def test_public_previews_leave_history_private_and_unchanged(
    dashboard: Dashboard,
) -> None:
    run, sessions, client, backend = dashboard

    async def verify() -> None:
        async with sessions.begin() as db:
            db.add(
                RetrievalRecord(
                    id=42, question="سؤال خاص", channel="api", outcome="empty"
                )
            )
        for path in ("/", "/search", "/preview/article"):
            response = await client.get(path)
            assert response.status_code == 200 and "سؤال خاص" not in response.text
            assert URL not in response.text and "Set-Cookie" not in response.headers
        backend.session_exists.assert_not_awaited()
        async with sessions() as db:
            rows = (await db.exec(select(RetrievalRecord))).all()
            assert [(row.id, row.question) for row in rows] == [(42, "سؤال خاص")]

    run(verify())
