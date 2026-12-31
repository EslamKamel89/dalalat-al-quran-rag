"""Anonymous HTTP retrieval with real PostgreSQL and controlled query embeddings."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

from bs4 import BeautifulSoup
from httpx import ASGITransport, AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from pytest import MonkeyPatch
from sqlmodel import col, select
from starlette.types import Receive, Scope, Send

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    SourceType,
)
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.articles.tests.dashboard.test_article_indexing import indexed  # noqa: F401
from src.core.config.settings import Settings
from src.embeddings.clients.embeddings import (
    EmbeddingAdapter,
    EmbeddingInputTooLong,
    EmbeddingResult,
)
from src.embeddings.models.embeddings import ChunkEmbedding
from src.embeddings.repositories.embeddings import resolve_embedding_configuration
from src.ingestion.tests.storage.dashboard_examples import Dashboard
from src.ingestion.tests.storage.database import (  # noqa: F401
    database,
    postgres_settings,
)
from src.main import create_app
from src.retrieval.models.history import RetrievalRecord
from src.retrieval.routes.mcp import ArticleResults
from src.retrieval.services import context, search
from src.retrieval.services.selection import Evidence

URL = "/retrieval/articles"
UI_KEYS = {"ui", "ui/resourceUri", "openai/outputTemplate"}
QUESTION = "ما الفرق بين منه وفيه؟"


@asynccontextmanager
async def mcp_client(
    postgres_settings: Settings, monkeypatch: MonkeyPatch
) -> AsyncIterator[ClientSession]:
    settings = postgres_settings.model_copy(update={"public_origin": "http://test"})
    monkeypatch.setattr("src.main.get_settings", lambda: settings)
    app = create_app()
    async with app.router.lifespan_context(app) as state:
        # HTTPX does not copy the server's lifespan state into each request.
        async def serve(scope: Scope, receive: Receive, send: Send) -> None:
            scope["state"] = dict(state or {})
            await app(scope, receive, send)

        async with AsyncClient(
            transport=ASGITransport(app=serve), base_url="http://test"
        ) as http:
            assert (await http.get("/mcp/")).status_code == 405
            for headers, expected in (
                ({"Origin": "https://other.example"}, 403),
                ({"Host": "other.example"}, 421),
            ):
                response = await http.post("/mcp/", json={}, headers=headers)
                assert response.status_code == expected
            async with streamable_http_client("http://test/mcp/", http_client=http) as (
                read,
                write,
                session_id,
            ), ClientSession(read, write) as client:
                await client.initialize()
                assert session_id() is None
                yield client


def test_mcp_contract(
    dashboard: Dashboard, postgres_settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    run, sessions, _, _ = dashboard
    provider = AsyncMock(return_value=[EmbeddingResult(0, [1.0] + [0.0] * 3071)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)

    async def verify() -> None:
        async with mcp_client(postgres_settings, monkeypatch) as client:
            (tool,) = (await client.list_tools()).tools
            assert (
                tool.name == "article_context"
                and tool.annotations
                and tool.annotations.readOnlyHint
            )
            # Neither MCP Apps nor legacy ChatGPT clients should discover a widget.
            assert UI_KEYS.isdisjoint(tool.meta or {})
            assert not (await client.list_resources()).resources
            assert not (await client.list_resource_templates()).resourceTemplates
            instructions = " ".join((tool.description or "").split())
            for phrase in (
                "standalone question",
                "lower ranks",
                "remains uncertain",
                "Cite only passages used in your answer.",
                "Link each distinct used passage to its chunk_url exactly as supplied",
                'For each chunk_url, use the exact article title followed by " — " '
                "and a summary of that passage in at most ten words as one clickable label.",
                "omit sources",
            ):
                assert phrase in instructions
            assert "unused evidence" not in instructions
            assert "article_url" not in instructions
            assert tool.inputSchema["required"] == ["question"]
            assert tool.outputSchema
            # A client discovers the citation field before requesting any passages.
            item = tool.outputSchema["properties"]["results"]["items"]
            fields = {
                "source_type",
                "title",
                "content",
                "section",
                "score",
                "chunk_url",
            }
            assert set(item["required"]) == set(item["properties"]) == fields
            assert item["additionalProperties"] is False
            for args in (
                {},
                {"question": " "},
                {"question": "x" * (search.MAX_QUESTION_CHARS + 1)},
                {"question": 42},
                {"question": "منه\x00فيه"},
                {"question": QUESTION, "channel": "api"},
            ):
                assert (await client.call_tool(tool.name, args)).isError
            provider.assert_not_awaited()
            # With no indexed articles, question 1 returns no sources. Question 2 fails independently.
            empty = await client.call_tool(tool.name, {"question": QUESTION})
            assert not empty.isError and empty.structuredContent == {"results": []}
            assert empty.content == [TextContent(type="text", text="لا توجد نتائج.")]
            provider.side_effect = RuntimeError("private provider detail")
            failure = await client.call_tool(tool.name, {"question": "سؤال آخر"})
            assert failure.isError and failure.content == [
                TextContent(type="text", text="Article retrieval unavailable")
            ]
        async with sessions() as db:
            records = (
                await db.exec(select(RetrievalRecord).order_by(col(RetrievalRecord.id)))
            ).all()
            assert [(r.channel, r.question, r.outcome, r.matches) for r in records] == [
                ("mcp", QUESTION, "empty", []),
                ("mcp", "سؤال آخر", "failed", []),
            ]

    run(verify())


def test_article_context(
    indexed: Dashboard, postgres_settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    run, sessions, client, backend = indexed
    client.cookies.clear()
    vector = [1.0] + [0.0] * 3071
    provider = AsyncMock(return_value=[EmbeddingResult(0, vector)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)

    async def verify() -> None:
        async with sessions.begin() as db:
            model = await resolve_embedding_configuration(
                db, selector=postgres_settings.active_embedding_model
            )
            article = await db.get(Article, 1)
            generation = await db.get(DocumentGeneration, 73)
            assert article and generation
            generation.embedding_model_id = model.id
            article.cleaned_html = "<p>منه</p><p>فيه</p>"
            for key, start, content in ((91, 0, "منه"), (90, 5, "فيه")):
                chunk = await db.get(DocumentChunk, key)
                assert chunk
                chunk.content, chunk.section = content, None
                chunk.start_offset, chunk.end_offset = start, start + len(content)
                values = vector if key == 91 else [0.8, 0.6] + [0.0] * 3070
                db.add(
                    ChunkEmbedding(
                        chunk_id=key, embedding_model_id=model.id, embedding=values
                    )
                )

        response = await client.post(URL, json={"question": QUESTION})
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        provider.assert_awaited_once_with([QUESTION])
        rows = response.json()
        assert [(r["rank"], r["chunk_id"]) for r in rows] == [(1, 91), (2, 90)]
        assert rows[0]["score"] == 1 and round(rows[1]["score"], 2) == 0.8
        for row in rows:
            assert (
                row["metric"] == "cosine_similarity" and row["distance_metric"] == "l2"
            )
            assert (
                row["embedding"]["id"] == model.id and row["retrieval_version"] == "v1"
            )
            assert row["section"] is None and row["article_id"] == 1
            assert "article_url" not in row
            assert (
                row["chunk_url"]
                == f"http://test/articles/100/generations/73/chunks/{row['chunk_id']}"
            )
            citation = await client.get(row["chunk_url"])
            assert citation.status_code == 200
            assert [
                n.text
                for n in BeautifulSoup(citation.text, "html.parser").select(
                    ".cited-passage"
                )
            ] == [row["content"]]

        async with sessions() as db:
            saved = (await db.exec(select(RetrievalRecord))).one()
            assert (saved.channel, saved.question, saved.outcome) == (
                "api",
                QUESTION,
                "success",
            )
            assert saved.matches == [
                {"chunk_id": r["chunk_id"], "score": r["score"]} for r in rows
            ]
        assert saved.resource_outcomes is None
        assert set(rows[0]) == {
            "rank",
            "score",
            "metric",
            "distance",
            "distance_metric",
            "article_id",
            "upstream_id",
            "title",
            "generation_id",
            "chunk_id",
            "chunk_index",
            "content",
            "section",
            "start_offset",
            "end_offset",
            "token_count",
            "embedding",
            "retrieval_version",
            "chunk_url",
        }
        mcp_rows = [
            {
                "source_type": "article",
                **{
                    key: row[key]
                    for key in ("title", "content", "section", "score", "chunk_url")
                },
            }
            for row in rows
        ]
        # A real database constraint failure during commit must leave the response intact.
        async with sessions.begin() as db:
            connection = await db.connection()
            await connection.exec_driver_sql(
                "ALTER TABLE retrieval_history ADD CONSTRAINT reject_insert CHECK (false) NOT VALID"
            )
        try:
            repeated = await client.post(URL, json={"question": QUESTION})
            assert repeated.status_code == 200 and repeated.json() == rows
            async with mcp_client(postgres_settings, monkeypatch) as mcp:
                result = await mcp.call_tool("article_context", {"question": QUESTION})
                assert not result.isError and result.structuredContent == {
                    "results": mcp_rows
                }
        finally:
            async with sessions.begin() as db:
                connection = await db.connection()
                await connection.exec_driver_sql(
                    "ALTER TABLE retrieval_history DROP CONSTRAINT reject_insert"
                )
        async with sessions() as db:
            assert len((await db.exec(select(RetrievalRecord))).all()) == 1
        # One MCP call for QUESTION embeds it once, even when two passages match.
        provider.reset_mock()
        async with mcp_client(postgres_settings, monkeypatch) as mcp:
            result = await mcp.call_tool("article_context", {"question": QUESTION})
            assert not result.isError and result.structuredContent == {
                "results": mcp_rows
            }
            provider.assert_awaited_once_with([QUESTION])
            assert UI_KEYS.isdisjoint(result.meta or {})
            evidence = ArticleResults.model_validate(result.structuredContent).results
            assert result.content == [
                TextContent(type="text", text="عدد المقاطع ذات الصلة: 2")
            ]
        async with sessions() as db:
            recorded = (
                await db.exec(select(RetrievalRecord).order_by(col(RetrievalRecord.id)))
            ).all()
            assert [entry.channel for entry in recorded] == ["api", "mcp"]
            assert recorded[0].matches == recorded[1].matches
        # Same candidates, one public submission. Navigation cannot record a second search.
        provider.reset_mock()
        public = await client.post("/search", data={"question": QUESTION})
        assert (
            public.status_code == 200 and public.headers["cache-control"] == "no-store"
        )
        page = BeautifulSoup(public.text, "html.parser")
        assert "عدد المقاطع: 2 · عدد المقالات: 1" in page.get_text()
        cards = page.select("article.reading-card")
        for card, row in zip(cards, evidence, strict=True):
            title, passage, score = card.select("h3, p, bdi")
            assert title.get_text() == row.title
            assert passage.get_text() == row.content
            assert score.get_text() == format(row.score, ".3f")
            toggle = card.select_one("button[aria-controls]")
            assert toggle and toggle.get("aria-controls") == passage["id"]
            assert card.select_one("p.result-passage") == passage
            assert not passage.has_attr(":class")
            assert card.get("data-expanded") != "true"
            assert card.get(":data-expanded") == "String(expanded)"
            link = card.select_one("a.btn-primary")
            assert link and link.has_attr("@click.stop")
            href = link.get("href")
            assert (
                isinstance(href, str)
                and str(client.base_url.join(href)) == row.chunk_url
            )
            reader = await client.get(href)
            assert reader.status_code == 200
            marks = BeautifulSoup(reader.text, "html.parser").select(".cited-passage")
            assert [mark.text for mark in marks] == [row.content]
        assert (await client.get("/search")).status_code == 200
        assert "/diagnostics/" not in public.text
        provider.assert_awaited_once_with([QUESTION])
        async with sessions() as db:
            public_record = (
                await db.exec(
                    select(RetrievalRecord).where(
                        col(RetrievalRecord.channel) == "public"
                    )
                )
            ).one()
            assert public_record.matches == recorded[0].matches
        backend.session_exists.assert_not_awaited()

    run(verify())


def test_article_context_errors(dashboard: Dashboard, monkeypatch: MonkeyPatch) -> None:
    run, sessions, client, _ = dashboard
    client.cookies.clear()
    provider = AsyncMock(return_value=[EmbeddingResult(0, [1.0] * 3072)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)
    body = {"question": QUESTION}

    async def verify() -> None:
        for invalid in (
            {},
            {"question": 1},
            {"question": " "},
            {"question": "x" * 8193},
            {"question": "a\0b"},
            {**body, "channel": "mcp"},
        ):
            assert (await client.post(URL, json=invalid)).status_code == 422
        provider.assert_not_awaited()
        provider.side_effect = EmbeddingInputTooLong("private")
        assert (await client.post(URL, json=body)).status_code == 422
        provider.side_effect = None
        empty = await client.post(URL, json=body)
        assert empty.status_code == 200 and empty.json() == []
        provider.side_effect = TimeoutError("private")
        failed = await client.post(URL, json=body)
        assert (
            failed.status_code == 503
            and "private" not in failed.text
            and QUESTION not in failed.text
        )
        async with sessions() as db:
            saved = (
                await db.exec(select(RetrievalRecord).order_by(col(RetrievalRecord.id)))
            ).all()
            assert [(r.outcome, r.matches) for r in saved] == [
                ("empty", []),
                ("failed", []),
            ]

        with monkeypatch.context() as patch:
            patch.setattr(
                search,
                "resolve_embedding_configuration",
                AsyncMock(side_effect=LookupError("private")),
            )
            calls = provider.await_count
            unavailable = await client.post(URL, json=body)
            assert (
                unavailable.status_code == 503 and unavailable.json() == failed.json()
            )
            assert provider.await_count == calls

        log = Mock()
        monkeypatch.setattr(context, "pr", log)
        monkeypatch.setattr(
            context, "RetrievalRecord", Mock(side_effect=RuntimeError(QUESTION))
        )
        assert (await client.post(URL, json=body)).json() == failed.json()
        provider.side_effect = None
        assert (await client.post(URL, json=body)).json() == []
        assert (
            sum(
                call.args[1] == "Retrieval.record_history"
                for call in log.call_args_list
            )
            == 2
        )
        assert QUESTION not in str(log.call_args_list)

    run(verify())


def test_independent_questions(dashboard: Dashboard, monkeypatch: MonkeyPatch) -> None:
    run, sessions, client, _ = dashboard
    client.cookies.clear()
    provider = AsyncMock(return_value=[EmbeddingResult(0, [1.0] * 3072)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)

    async def verify() -> None:
        questions = ["  " + QUESTION + "  ", "ما معنى النسخ؟", QUESTION]
        for question in questions:
            response = await client.post(URL, json={"question": question})
            assert response.status_code == 200 and response.json() == []
        assert [call.args[0] for call in provider.await_args_list] == [
            [q.strip()] for q in questions
        ]
        async with sessions() as db:
            records = (
                await db.exec(select(RetrievalRecord).order_by(col(RetrievalRecord.id)))
            ).all()
            assert [record.question for record in records] == questions
            assert all(
                record.channel == "api" and record.outcome == "empty"
                for record in records
            )

    run(verify())


def test_public_search_states(dashboard: Dashboard, monkeypatch: MonkeyPatch) -> None:
    run, sessions, client, _ = dashboard
    client.cookies.clear()
    provider = AsyncMock(return_value=[EmbeddingResult(0, [1.0] * 3072)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)

    async def verify() -> None:
        for invalid in ("", "  ", "x" * 8193):
            assert (
                await client.post("/search", data={"question": invalid})
            ).status_code == 422
        provider.assert_not_awaited()
        question = "<script>alert(1)</script>"
        # The public form owns its channel even if a client supplies an extra field.
        empty = await client.post(
            "/search", data={"question": question, "channel": "mcp"}
        )
        assert empty.status_code == 200 and "لم نعثر" in empty.text
        assert question not in empty.text and "&lt;script&gt;" in empty.text
        provider.side_effect = TimeoutError("private")
        failed = await client.post("/search", data={"question": QUESTION})
        assert failed.status_code == 503 and not failed.content
        assert failed.headers["cache-control"] == "no-store"
        assert provider.await_count == 2
        async with sessions() as db:
            saved = (
                await db.exec(select(RetrievalRecord).order_by(col(RetrievalRecord.id)))
            ).all()
            assert [row.question for row in saved] == [question, QUESTION]
            assert all(row.matches == [] for row in saved)
            assert [(row.channel, row.outcome) for row in saved] == [
                ("public", "empty"),
                ("public", "failed"),
            ]

    run(verify())


def test_public_card_content(
    dashboard: Dashboard, postgres_settings: Settings, monkeypatch: MonkeyPatch
) -> None:
    run, sessions, client, _ = dashboard
    client.cookies.clear()

    async def verify() -> None:
        async with sessions() as db:
            model = await resolve_embedding_configuration(
                db, selector=postgres_settings.active_embedding_model
            )
        # The three-line preview is CSS only. The complete text must survive expansion.
        content = "سطر طويل من المقال\n" * 40 + "<script>private()</script>"
        rows = [
            Evidence(
                source_type=SourceType.ARTICLE,
                metadata={},
                rank=rank,
                score=0.8,
                distance=0.632455532,
                source_id=local,
                upstream_id=upstream,
                title="<b>عنوان</b>",
                generation_id=local,
                chunk_id=key,
                chunk_index=rank - 1,
                chunk_text=content,
                section=section,
                start_offset=None,
                end_offset=None,
                token_count=500,
                embedding=model,
                retrieval_version="v1",
                chunk_url=f"http://test/articles/{upstream}/generations/{local}/chunks/{key}",
            )
            for rank, (local, upstream, key, section) in enumerate(
                [
                    (17, 64, 91, "<i>قسم</i>"),
                    (17, 64, 90, "<b>عنوان</b>"),
                    (21, 116, 93, None),
                ],
                1,
            )
        ]
        retrieve = AsyncMock(return_value=rows)
        monkeypatch.setattr("src.public.routes.pages.retrieve_articles", retrieve)
        response = await client.post("/search", data={"question": QUESTION})
        retrieve.assert_awaited_once()
        assert response.status_code == 200
        page = BeautifulSoup(response.text, "html.parser")
        assert "عدد المقاطع: 3 · عدد المقالات: 2" in page.get_text()
        assert not page.select("script, b, i")
        assert page.get_text().count("<b>عنوان</b>") == 3
        assert page.get_text().count("<i>قسم</i>") == 1
        for card, row in zip(page.select("article.reading-card"), rows, strict=True):
            (passage,) = card.select(".result-passage")
            assert passage.get_text() == content
            assert passage["id"] == f"passage-{row.chunk_id}"
            (badge,) = card.select(".badge span")
            assert badge.text == str(row.rank)
            (toggle,) = card.select("button[aria-controls]")
            assert toggle.get(":aria-expanded") == "expanded"
            assert toggle["aria-controls"] == passage["id"]

    run(verify())
