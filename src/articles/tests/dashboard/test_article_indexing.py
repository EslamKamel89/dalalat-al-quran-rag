"""Exercise retained article builds and private, single-vector reads."""

import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from bs4 import BeautifulSoup
from pydantic import TypeAdapter
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.repositories.dashboard import read_article_detail, read_article_page
from src.articles.repositories.dashboard_indexing import read_input_source
from src.articles.schemas.dashboard import (
    ArticleDetail,
    ArticleRow,
    ArticleTotals,
    InputSource,
)
from src.articles.services.tokenization import build_embedding_input
from src.ingestion.services.tokenization import count_tokens
from src.articles.tests.dashboard.examples import URL, seed_articles
from src.embeddings.clients.embeddings import EmbeddingAdapter
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel

DETAIL = URL + "/1"
HX = {"HX-Request": "true"}
CONTENT = "نص طويل <b>للاستشهاد</b> " * 50
INPUT = DETAIL + "/generations/73/chunks/91/input"
VECTOR = DETAIL + "/generations/73/chunks/91/vectors/801"


@pytest.fixture
def indexed(dashboard, monkeypatch):
    run, sessions, client, backend = dashboard
    provider = AsyncMock()
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)

    async def populate():
        await seed_articles(sessions, 3)
        now = datetime.now(UTC)
        async with sessions.begin() as session:
            for model in (801, 802):
                session.add(
                    EmbeddingModel(
                        id=model,
                        provider="fixture",
                        model_name=f"demo-{model}",
                        dimensions=3,
                        configuration_key=f"key-{model}",
                        configuration={"prefix": "عنوان"},
                        version="v1",
                    )
                )
            await session.flush()
            for build, owner, resource in (
                (72, 1, SourceType.ARTICLE),
                (73, 1, SourceType.ARTICLE),
                (74, 2, SourceType.ARTICLE),
                (75, 1, SourceType.TAG),
            ):
                complete = build == 73
                session.add(
                    DocumentGeneration(
                        id=build,
                        source_id=owner,
                        source_type=resource,
                        expected_chunk_count=2,
                        persisted_chunk_count=2 if complete else 1,
                        created_at=now,
                        status=(
                            DocumentGenerationStatus.COMPLETE
                            if complete
                            else DocumentGenerationStatus.BUILDING
                        ),
                        completed_at=now if complete else None,
                        embedding_model_id=801 if complete else None,
                        source_version_at=now,
                        source_ingested_at=now if complete else None,
                    )
                )
            await session.flush()
            article = await session.get(Article, 1)
            article.active_generation_id = 73
            # 95 and 96 reference a valid article generation with the wrong resource or owner.
            for item, build, owner, index in (
                (90, 73, 1, 1),
                (91, 73, 1, 0),
                (92, 72, 1, 0),
                (93, 74, 2, 0),
                (94, 75, 1, 0),
                (95, 73, 1, 2),
                (96, 73, 2, 3),
            ):
                session.add(
                    DocumentChunk(
                        id=item,
                        generation_id=build,
                        source_id=owner,
                        chunk_index=index,
                        source_type=(
                            SourceType.TAG if item in (94, 95) else SourceType.ARTICLE
                        ),
                        content=CONTENT if item == 91 else f"text-{item}",
                        section="الباب",
                        start_offset=0,
                        end_offset=len(CONTENT),
                        token_count=456,
                        source_version_at=now,
                    )
                )
            await session.flush()
            for item in (90, 91, 93, 94, 95, 96):
                session.add(
                    ChunkEmbedding(
                        chunk_id=item,
                        embedding_model_id=801,
                        embedding=[0.8125, item, 0],
                    )
                )
            session.add(
                ChunkEmbedding(
                    chunk_id=91, embedding_model_id=802, embedding=[0.6875, 0, 1]
                )
            )

    run(populate())
    yield dashboard
    provider.assert_not_called()


def test_dashboard_projections(indexed) -> None:
    run, sessions, _, _ = indexed

    async def verify() -> None:
        async with sessions() as session:
            # Check the real PostgreSQL column labels and types at each mapping boundary.
            page = await read_article_page(session, 1, {})
            totals = page["totals"]
            assert (
                TypeAdapter(ArticleTotals).validate_python(totals, strict=True)
                == totals
            )
            for row in page["rows"]:
                assert TypeAdapter(ArticleRow).validate_python(row, strict=True) == row

            for tab, extra in (
                ("overview", set()),
                ("passages", {"cleaned"}),
                (
                    "comparison",
                    {"original", "cleaned", "original_length", "cleaned_length"},
                ),
            ):
                article = await read_article_detail(session, 1, tab)
                assert article is not None
                assert (
                    TypeAdapter(ArticleDetail).validate_python(article, strict=True)
                    == article
                )
                assert set(article) == ArticleDetail.__required_keys__ | extra

            source = await read_input_source(session, 1, 73, 91)
            assert source is not None
            assert (
                TypeAdapter(InputSource).validate_python(source, strict=True) == source
            )

    run(verify())


def assert_preview_modes(panel, text, tag):
    viewer = panel.select_one("[data-chunk-preview]")
    assert [button.text for button in viewer.select("button")] == [
        "Preview",
        "Raw text",
    ]
    (raw,) = viewer.select("pre code")
    assert raw.text == text and not raw.find()
    assert raw.parent["dir"] == "rtl" and raw.parent["lang"] == "ar"
    preview = viewer.find(tag, lang="ar", dir="rtl")
    assert preview.text == text and not preview.select("script, img, b")
    assert len(viewer.select("[x-show]")) == 2


def test_index_navigation(indexed):
    run, _, client, _ = indexed

    async def panel(target):
        response = await client.get(target, headers=HX)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        assert "0.8125" not in response.text and "0.6875" not in response.text
        return BeautifulSoup(response.text, "html.parser")

    async def verify():
        builds = await panel(DETAIL + "?tab=generations&page=3")
        assert [s["id"] for s in builds.select("[id^=generation-]")] == [
            "generation-73",
            "generation-72",
        ]
        active = builds.select_one("#generation-73")
        assert "Active" in active.text and "demo-801" in active.text
        assert [v.text for v in active.select("dd")[2:5]] == ["801", "2", "2"]
        partial = builds.select_one("#generation-72")
        assert (
            "Incomplete" in partial.text and "Pinned model unavailable" in partial.text
        )
        assert [v.text for v in partial.select("dd")[3:5]] == ["2", "1"]
        assert (
            not builds.select("[id^=chunk-], summary[hx-get]")
            and CONTENT not in builds.text
        )
        assert len(active.select("a")) == 1 and "generation=73" in active.a["href"]
        chunks = await panel(active.a["href"])
        assert chunks.select_one("#tab-generations[aria-current]")
        assert not chunks.select("#tab-chunks, #tab-embeddings")
        assert [s["id"] for s in chunks.select("[id^=chunk-]")] == [
            "chunk-91",
            "chunk-90",
        ]
        first = chunks.select_one("#chunk-91")
        assert first.select_one('p[lang="ar"][dir="rtl"]')
        assert first.select_one('dd bdi[lang="ar"][dir="rtl"]').text == "الباب"
        assert_preview_modes(first, CONTENT, "p")
        assert first.p.text == CONTENT and first.p.b is None
        assert [v.text for v in first.select("dd")][:5] == [
            "0",
            "الباب",
            "456",
            "0",
            str(len(CONTENT)),
        ]
        assert "page=3" in chunks.select_one("section a")["href"]
        assert "عنوان المقال:" not in chunks.text
        assert first.select_one("button[hx-get]")["hx-get"] == INPUT
        for card in chunks.select("[id^=chunk-]"):
            controls = card.select("button[aria-controls]")
            assert [b.text for b in controls] == ["Chunk content", "Embedding input"]
            assert all(card.find(id=b["aria-controls"]) for b in controls)
            assert controls[1]["hx-target"] == "#" + controls[1]["aria-controls"]
        vectors = first.details
        assert not vectors.has_attr("open") and "(2)" in vectors.summary.text
        assert chunks.select_one("#chunk-90 summary[hx-get]")[
            "hx-get"
        ] == VECTOR.replace("91", "90")
        for control in chunks.select("summary[hx-get]"):
            assert control["hx-trigger"] == "click once"
            assert len(chunks.select(control["hx-target"])) == 1
        assert [s["hx-get"] for s in vectors.select("summary[hx-get]")] == [
            VECTOR,
            VECTOR[:-1] + "2",
        ]
        assert (
            "key-801" in vectors.text
            and "demo-802" in vectors.text
            and "different model" in vectors.text
        )
        assert vectors.select("dd")[1].text == "3"
        assert json.loads(vectors.pre.text) == {"prefix": "عنوان"}
        missing = await panel(partial.a["href"])
        assert "No embedding stored" in missing.text and not missing.select(
            "summary[hx-get]"
        )
        assert "No generations stored" in (await panel(URL + "/3?tab=generations")).text

    run(verify())


def test_owned_vector_and_access(indexed):
    run, _, client, backend = indexed

    async def verify():
        for path, values in (
            (VECTOR, [0.8125, 91, 0]),
            (VECTOR[:-1] + "2", [0.6875, 0, 1]),
        ):
            response = await client.get(path, headers=HX)
            assert (
                response.status_code == 200
                and response.headers["cache-control"] == "no-store"
            )
            fragment = BeautifulSoup(response.text, "html.parser")
            assert (
                len(fragment.select("pre")) == 1
                and json.loads(fragment.pre.text) == values
            )
        for target in (
            INPUT.replace("/1/", "/2/"),
            INPUT.replace("73", "72"),
            INPUT.replace("91", "95"),
            INPUT.replace("91", "96"),
            INPUT.replace("91", str(2**63)),
            INPUT.replace("73", "75").replace("91", "94"),
            VECTOR.replace("/1/", "/2/"),
            VECTOR.replace("73", "72"),
            VECTOR.replace("91", "90")[:-1] + "2",
            VECTOR.replace("91", "95"),
            VECTOR.replace("91", "96"),
            VECTOR.replace("801", str(2**63)),
            VECTOR.replace("73", "75").replace("91", "94"),
            VECTOR.replace("73", "74").replace("91", "93"),
            DETAIL + "?tab=chunks",
            DETAIL + "?tab=embeddings",
            DETAIL + "?tab=chunks&generation=73",
            DETAIL + "?tab=generations&generation=74",
            DETAIL + "?tab=generations&generation=75",
            DETAIL + "?tab=generations&generation=999",
            DETAIL + "?tab=generations&generation=bad",
        ):
            assert (await client.get(target, headers=HX)).status_code == 404
        client.cookies.clear()
        backend.session_exists.return_value = False
        for auth in (
            {},
            {"Authorization": "test-only"},
            {"Cookie": "admin_session=expired"},
        ):
            for headers in ({}, HX):
                for path in (VECTOR, INPUT):
                    response = await client.get(path, headers={**auth, **headers})
                    assert response.status_code == (401 if headers else 303)
                    assert (
                        "0.8125" not in response.text and "نص طويل" not in response.text
                    )

    run(verify())


def test_bounded_pages(indexed):
    run, sessions, client, _ = indexed

    async def verify():
        async with sessions.begin() as session:
            for index in range(19):
                session.add(
                    DocumentGeneration(
                        id=200 + index,
                        source_id=1,
                        source_type=SourceType.ARTICLE,
                        expected_chunk_count=0,
                        persisted_chunk_count=0,
                        created_at=datetime.now(UTC),
                        status=DocumentGenerationStatus.RETIRED,
                    )
                )
            for index in range(1, 21):
                session.add(
                    DocumentChunk(
                        id=100 + index,
                        generation_id=72,
                        source_id=1,
                        source_type=SourceType.ARTICLE,
                        chunk_index=index,
                        content=f"page-{index}",
                    )
                )
        builds = BeautifulSoup(
            (await client.get(DETAIL + "?tab=generations&page=4")).text, "html.parser"
        )
        empty = await client.get(
            builds.select_one("#generation-218 a")["href"], headers=HX
        )
        assert "No chunks stored" in empty.text
        assert len(builds.select("[id^=generation-]")) == 20
        next_builds = builds.select_one('[rel="next"]')["href"]
        assert "generation=" not in next_builds
        last = BeautifulSoup(
            (await client.get(next_builds, headers=HX)).text, "html.parser"
        )
        assert last.select_one("#generation-72") and not last.select_one(
            "#generation-73"
        )
        target = last.select_one("#generation-72 a")["href"]
        assert "versions_page=2" in target
        first = BeautifulSoup((await client.get(target)).text, "html.parser")
        assert len(first.select("[id^=chunk-]")) == 20
        link = first.select_one('[rel="next"]')["href"]
        assert "page=4" in link and "part=2" in link and "generation=72" in link
        second = BeautifulSoup((await client.get(link, headers=HX)).text, "html.parser")
        assert len(second.select("[id^=chunk-]")) == 1
        assert (
            "#120" in second.text
            and second.select_one('[rel="prev"]')["href"] == target
        )
        assert not second.select_one('[rel="next"]')
        assert second.select_one("section a")["href"] == next_builds

    run(verify())


@pytest.mark.parametrize("section", [None, "باب <b>الصيام</b>"])
def test_embedding_input(indexed, section):
    run, sessions, client, _ = indexed
    title = "الصيام <script>مثال</script>"
    content = "  نص\r\n'&<img src=x>\n\n"
    expected = build_embedding_input(
        input_format_version="v1",
        article_title=title,
        section=section,
        content=content,
    )
    total = count_tokens(expected, encoding="cl100k_base")

    async def verify():
        async with sessions.begin() as session:
            model = (
                await session.exec(
                    select(EmbeddingModel).where(
                        EmbeddingModel.configuration_key == "openai-large-v1"
                    )
                )
            ).one()
            article = await session.get(Article, 1)
            build = await session.get(DocumentGeneration, 73)
            chunk = await session.get(DocumentChunk, 91)
            article.name, article.updated_at = title, build.source_version_at
            build.source_ingested_at = article.last_ingestion_time
            build.embedding_model_id = model.id
            chunk.section, chunk.content, chunk.token_count = section, content, total

        response = await client.get(INPUT, headers=HX)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "no-store"
        )
        preview = BeautifulSoup(response.text, "html.parser")
        assert not preview.select("script, img, b, .alert-warning")
        assert preview.select_one('[data-input][lang="ar"][dir="rtl"]').text == expected
        assert_preview_modes(preview, expected, "div")
        assert preview.mark.text == expected.removesuffix(content)
        assert (
            json.loads(preview.select_one("button[data-source]")["data-source"])
            == expected
        )
        assert (
            "clipboard.writeText" in preview.select_one("button[data-source]")["@click"]
        )
        assert [dd.text for dd in preview.select("dd")] == [
            "text-embedding-3-large",
            "v1",
            "cl100k_base",
            str(count_tokens(content, encoding="cl100k_base")),
            str(total),
            "8192",
            str(total),
            "Match",
        ]
        async with sessions.begin() as session:
            article = await session.get(Article, 1)
            article.name, article.updated_at = "عنوان جديد", None
            chunk = await session.get(DocumentChunk, 91)
            chunk.token_count = 1
        stale = BeautifulSoup((await client.get(INPUT)).text, "html.parser")
        assert "historical title" in stale.text and "Mismatch" in stale.text
        assert "عنوان جديد" in stale.mark.text

    run(verify())


def test_unavailable_pin_and_missing_vector(indexed):
    run, sessions, client, _ = indexed
    missing = DETAIL + "/generations/72/chunks/92/input"

    async def verify():
        for path in (missing, INPUT):
            response = await client.get(path, headers=HX)
            assert (
                response.status_code == 200
                and "missing or unsupported" in response.text
            )
            assert "data-source" not in response.text
        async with sessions.begin() as session:
            build = await session.get(DocumentGeneration, 72)
            build.embedding_model_id = (
                await session.exec(
                    select(EmbeddingModel.id).where(
                        EmbeddingModel.configuration_key == "openai-large-v1"
                    )
                )
            ).one()
            chunk = await session.get(DocumentChunk, 92)
            chunk.token_count = None
            chunk.content = " مثال" * 8200
        preview = BeautifulSoup(
            (await client.get(missing, headers=HX)).text, "html.parser"
        )
        assert "Input exceeds" in preview.text and "historical title" in preview.text
        assert [dd.text for dd in preview.select("dd")][-2:] == [
            "Not recorded",
            "Unavailable",
        ]

    run(verify())


def test_unknown_source_version(indexed):
    run, sessions, client, _ = indexed

    async def verify():
        async with sessions.begin() as session:
            build = await session.get(DocumentGeneration, 73)
            article = await session.get(Article, 1)
            chunk = await session.get(DocumentChunk, 91)
            build.embedding_model_id = (
                await session.exec(
                    select(EmbeddingModel.id).where(
                        EmbeddingModel.configuration_key == "openai-large-v1"
                    )
                )
            ).one()
            build.source_ingested_at = article.last_ingestion_time
            build.source_version_at = article.updated_at = chunk.source_version_at = (
                None
            )
        response = await client.get(INPUT, headers=HX)
        assert response.status_code == 200
        assert "historical title may differ" in response.text
        assert "data-input" in response.text

    run(verify())


def test_session_store_failure_blocks_inspection(indexed):
    run, _, client, backend = indexed
    backend.session_exists.side_effect = OSError("private store detail")

    async def verify():
        for path in (URL, DETAIL, INPUT, VECTOR):
            response = await client.get(
                path, headers={**HX, "Authorization": "test-only"}
            )
            assert response.status_code == 503
            assert "private store detail" not in response.text
            assert "0.8125" not in response.text and "نص طويل" not in response.text

    run(verify())
