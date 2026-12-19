import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
import tiktoken

from src.articles.repositories.storage import ArticleSnapshot, IndexingCandidate
from src.articles.services.chunking import build_embedding_input, chunk_article
from src.articles.services.cleaning import clean_article_html
from src.articles.services.indexing import _chunk_prepared_article
from src.articles.services.passages import extract_passages
from src.articles.services.tokenization import count_tokens, get_tokenizer
from src.core.config.settings import Settings
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.retrieval.repositories.embeddings import (
    EmbeddingConfiguration,
    resolve_embedding_configuration,
)


@pytest.fixture
def configuration():
    return EmbeddingConfiguration(
        id=2,
        provider="openai",
        model_name="text-embedding-3-large",
        dimensions=3072,
        version="1",
        encoding="cl100k_base",
        max_input_tokens=8192,
        input_format_version="v1",
    )


def test_saved_corpus(database):
    run, sessions = database
    settings = Settings(
        _env_file=None,
        chunk_size_tokens=640,
        chunk_overlap_tokens=64,
        active_embedding_model="openai-large-v1",
        openai_api_key=None,
    )

    async def resolve():
        async with sessions() as session:
            return await resolve_embedding_configuration(
                session, selector=settings.active_embedding_model
            )

    config = run(resolve())
    tokenizer = tiktoken.get_encoding(config.encoding)
    path = Path(__file__).resolve().parents[4] / "docs/ioqs_articles_sample.json"
    articles = json.loads(path.read_text(encoding="utf-8"))["articles"]
    assert len({a["id"] for a in articles}) == len(articles) == 20
    passage_count = group_count = overlapping = 0
    counts = []
    for article in articles:
        cleaned = clean_article_html(article["description"])
        assert cleaned.indexable
        passages = extract_passages(cleaned.html)
        passage_count += len(passages)
        text = "\n\n".join(p.page_content for p in passages)
        # Derive group boundaries directly from headings, including repeated titles.
        boundaries = [0]
        for p in passages:
            start, end = p.metadata["start_offset"], p.metadata["end_offset"]
            assert text[start:end] == p.page_content
            if start and p.metadata["element_type"] in {
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
            }:
                boundaries.append(start)
        group_count += len(boundaries)
        chunks = chunk_article(
            passages=passages,
            article_title=article["name"],
            settings=settings,
            configuration=config,
        )
        previous = 0
        for index, chunk in enumerate(chunks):
            start, end = chunk.start_offset, chunk.end_offset
            assert chunk.chunk_index == index and 0 <= start < end <= len(text)
            assert chunk.source_id is chunk.upstream_id is None
            assert end > previous and text[start:end] == chunk.content
            assert not text[previous:start].strip()
            assert not any(start < boundary < end for boundary in boundaries)
            if start < previous:
                overlapping += 1
                assert len(tokenizer.encode_ordinary(text[start:previous])) <= 64
            previous = end
            prefix = "عنوان المقال: " + article["name"]
            if chunk.section:
                prefix += "\nالقسم: " + chunk.section
            assert chunk.embedding_input == prefix + "\n\n" + chunk.content
            measured = len(tokenizer.encode_ordinary(chunk.embedding_input))
            assert measured == chunk.token_count <= 640
            counts.append(measured)
        assert not text[previous:].strip()
    assert (
        passage_count,
        group_count,
        len(counts),
        sum(counts),
        max(counts),
        overlapping,
    ) == (1865, 35, 397, 216875, 640, 360)


def test_encoding_isolation_and_boundaries(configuration, monkeypatch):
    # Synthetic character counts expose any splitter that silently uses the default.
    real = tiktoken.get_encoding("cl100k_base")
    calls = []

    class Characters:
        name = "characters"

        def encode_ordinary(self, text):
            return list(text)

    def load(name):
        calls.append(name)
        assert name in ("characters", "cl100k_base")
        return Characters() if name == "characters" else real

    get_tokenizer.cache_clear()
    monkeypatch.setattr(tiktoken, "get_encoding", load)
    try:
        assert count_tokens("hello", encoding="characters") == 5
        assert count_tokens("hello", encoding="cl100k_base") == 1
        assert count_tokens("hello", encoding="characters") == 5
        assert calls == ["characters", "cl100k_base"]
        config = replace(configuration, encoding="characters", max_input_tokens=64)
        settings = Settings(
            _env_file=None, chunk_size_tokens=64, chunk_overlap_tokens=8
        )
        prefix = "عنوان المقال: س\n\n"
        available = 64 - len(prefix)

        def chunks(text):
            return chunk_article(
                passages=extract_passages(text),
                article_title="س",
                settings=settings,
                configuration=config,
            )

        exact = chunks("س" * available)
        assert len(exact) == 1 and exact[0].token_count == 64
        assert len(chunks("س" * (available + 1))) == 2
        word = "بِ" * 80
        split = chunks(word)
        assert "".join(c.content for c in split) == word
        assert all(c.content == "بِ" * (len(c.content) // 2) for c in split)
        assert all(c.token_count == len(c.embedding_input) <= 64 for c in split)
        with pytest.raises(ValueError, match="grapheme"):
            chunks("ب" + "ِ" * 70)
        # Only the final word fits with the next passage, reducing overlap below 8.
        pair = chunks(
            "<p>"
            + "x" * (available - 8)
            + " abc def</p><p>"
            + "y" * (available - 5)
            + "</p>"
        )
        assert len(pair) == 2 and pair[1].content.startswith("def\n\n")
        assert pair[0].end_offset - pair[1].start_offset == 3
        assert all(c.token_count == 64 for c in pair)
        assert calls == ["characters", "cl100k_base"]
    finally:
        get_tokenizer.cache_clear()


def test_format_limits_and_sections(configuration):
    settings = Settings(_env_file=None, chunk_size_tokens=64, chunk_overlap_tokens=0)
    html = "<h2>الصيام</h2><p><span>كُتِ</span><span>بَ</span> عليكم</p>" * 2
    candidate = IndexingCandidate(
        817, ArticleSnapshot(17, "فقه", datetime.now(UTC), None)
    )
    chunks = _chunk_prepared_article(
        cleaned_html=html,
        candidate=candidate,
        settings=settings,
        configuration=configuration,
    )
    assert len(chunks) == 2
    for c in chunks:
        assert (c.source_id, c.upstream_id) == (17, 817)
        assert (
            c.embedding_input
            == "عنوان المقال: فقه\nالقسم: الصيام\n\nالصيام\n\nكُتِبَ عليكم"
        )
    assert chunks[1].start_offset == chunks[0].end_offset + 2
    passages = extract_passages(html)
    for invalid, reason in [
        (replace(configuration, max_input_tokens=63), "input limit"),
        (replace(configuration, input_format_version="v2"), "format"),
    ]:
        with pytest.raises(ValueError, match=reason):
            chunk_article(
                passages=passages,
                article_title="فقه",
                settings=settings,
                configuration=invalid,
            )
    with pytest.raises(ValueError, match="prefix"):
        chunk_article(
            passages=passages,
            article_title="فقه " * 100,
            settings=settings,
            configuration=configuration,
        )
    assert (
        build_embedding_input(
            article_title="س", section=None, content="نص", input_format_version="v1"
        )
        == "عنوان المقال: س\n\nنص"
    )
    assert count_tokens("<|endoftext|>", encoding=configuration.encoding) > 1
