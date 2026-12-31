import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
import tiktoken

from src.articles.models.storage import SourceType
from src.articles.repositories.articles import ArticleSnapshot
from src.articles.repositories.indexing import IndexingCandidate
from src.articles.services.chunking import chunk_article
from src.articles.services.cleaning import clean_article_html
from src.articles.services.chunk_processing import _chunk_prepared_article
from src.ingestion.services.chunk_rules import ChunkRules
from src.ingestion.services.chunking import chunk_passages
from src.ingestion.services.embedding import checked_embedding_input
from src.ingestion.services.passages import extract_passages
from src.articles.services.tokenization import build_embedding_input
from src.ingestion.services.tokenization import (
    count_tokens,
    get_tokenizer,
)
from src.core.config.settings import Settings
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.repositories.embeddings import (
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
    ) == (1865, 35, 370, 198020, 640, 125)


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
        # "def" would fit, but repeating it would cut the paragraph.
        pair = chunks(
            "<p>"
            + "x" * (available - 8)
            + " abc def</p><p>"
            + "y" * (available - 5)
            + "</p>"
        )
        assert len(pair) == 2 and pair[1].content == "y" * (available - 5)
        assert pair[1].start_offset == pair[0].end_offset + 2
        assert [c.token_count for c in pair] == [64, 59]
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


@pytest.mark.parametrize(
    "html",
    [
        None,
        "",
        "<p>&nbsp; … --- ۝</p>",
        '<div lang="ar" dir="rtl" title="عنوان">---</div>',
        "<script>نص</script><style>body{color:red}</style><!--تعليق-->",
        "<iframe>مقال</iframe><svg><text>عنوان</text></svg>",
    ],
)
def test_only_sanitized_text_is_indexable(html):
    cleaned = clean_article_html(html)
    assert not cleaned.indexable
    assert clean_article_html(cleaned.html) == cleaned
    assert not any(
        word in cleaned.html for word in ("تعليق", "عنوان", "نص", "مقال", "color")
    )


@pytest.fixture
def word_article():
    # Styled spans split one Arabic word. Neither bold nor underline starts a section.
    return """
    <div dir="rtl" lang="ar" onclick="unsafe()">
      <p class="MsoNormal"><span style="color:red">كُتِ</span><span>بَ</span> عَلَيْكُمُ<o:p>&nbsp;</o:p></p>
      <p><b>الصِّيَامُ</b><br><u>شرح الآية</u></p>
      <ol><li>الأول</li><li>الثاني</li></ol>
      <ul><li>فوائد</li><li>أحكام</li></ul>
      <script>unsafe()</script><a href="javascript:unsafe()">المصدر</a>
    </div>"""


def test_word_html_without_headings(word_article):
    cleaned = clean_article_html(word_article)
    assert cleaned.indexable and clean_article_html(cleaned.html) == cleaned
    assert 'dir="rtl"' in cleaned.html and 'lang="ar"' in cleaned.html
    assert not any(
        x in cleaned.html
        for x in ("MsoNormal", "unsafe", "href", "style=", "o:p", "onclick")
    )
    passages = extract_passages(cleaned.html)
    expected = [
        "كُتِبَ عَلَيْكُمُ",
        "الصِّيَامُ",
        "شرح الآية",
        "الأول",
        "الثاني",
        "فوائد",
        "أحكام",
        "المصدر",
    ]
    assert [p.page_content for p in passages] == expected
    assert [p.metadata["element_type"] for p in passages[3:7]] == ["li"] * 4
    readable = "\n\n".join(expected)
    for index, passage in enumerate(passages):
        meta = passage.metadata
        assert meta["passage_index"] == index and meta["section"] is None
        assert readable[meta["start_offset"] : meta["end_offset"]] == expected[index]
    assert clean_article_html("<p>١٢٣</p>").indexable


@pytest.mark.parametrize("size,overlap", [(640, 64), (96, 12), (96, 0)])
def test_rtl_split_citations_and_section_reset(
    configuration, monkeypatch, size, overlap
):
    for key in ("APP_CHUNK_SIZE_TOKENS", "APP_CHUNK_OVERLAP_TOKENS"):
        monkeypatch.delenv(key, raising=False)
    settings = (
        Settings(_env_file=None)
        if size == 640
        else Settings(
            _env_file=None, chunk_size_tokens=size, chunk_overlap_tokens=overlap
        )
    )
    assert (settings.chunk_size_tokens, settings.chunk_overlap_tokens) == (
        size,
        overlap,
    )
    phrase = "كُتِبَ عَلَيْكُمُ الصِّيَامُ"
    paragraph = " ".join([phrase] * 100)
    html = f'<h2>باب<br>الصيام</h2><p dir="rtl">{paragraph}</p><h2>باب الصيام</h2><p>الخاتمة</p>'
    readable = "\n\n".join(["باب الصيام", paragraph, "باب الصيام", "الخاتمة"])
    boundary = readable.rindex("باب الصيام")
    candidate = IndexingCandidate(
        817, ArticleSnapshot(17, "فقه", datetime.now(UTC), None)
    )
    chunks = _chunk_prepared_article(
        cleaned_html=clean_article_html(html).html,
        candidate=candidate,
        settings=settings,
        configuration=configuration,
    )
    assert len(chunks) > 2 and chunks[-1].start_offset == boundary
    assert chunks[-2].end_offset == boundary - 2
    tokenizer = tiktoken.get_encoding(configuration.encoding)
    previous = 0
    for index, chunk in enumerate(chunks):
        start, end = chunk.start_offset, chunk.end_offset
        assert (chunk.source_id, chunk.upstream_id, chunk.chunk_index) == (
            17,
            817,
            index,
        )
        assert chunk.section == "باب الصيام" and readable[start:end] == chunk.content
        assert end > previous and not readable[previous:start].strip()
        assert len(tokenizer.encode_ordinary(readable[start:previous])) <= overlap
        expected = "عنوان المقال: فقه\nالقسم: باب الصيام\n\n" + chunk.content
        assert chunk.embedding_input == expected
        assert len(tokenizer.encode_ordinary(expected)) == chunk.token_count <= size
        previous = end
    assert previous == len(readable)


@pytest.mark.parametrize(
    "metadata,reason",
    [
        ({"source_id": 17}, "Incomplete"),
        ({"source_id": 17, "upstream_id": 817, "source_type": "tag"}, "source type"),
        ({"source_id": 17, "upstream_id": 817}, "different articles"),
    ],
)
def test_mixed_passage_identity_rejected(configuration, metadata, reason):
    passages = extract_passages("<p>مقدمة</p><p>شرح</p>")
    passages[0].metadata.update(metadata)
    with pytest.raises(ValueError, match=reason):
        chunk_article(
            passages=passages,
            article_title="فقه",
            settings=Settings(_env_file=None),
            configuration=configuration,
        )


@pytest.mark.parametrize(
    "overlap,remaining,expected",
    [
        (0, 12, ""),  # Disabled even when there is space.
        (2, 12, ""),  # Last paragraph alone exceeds overlap.
        (3, 12, "c c c"),  # Exact overlap limit.
        (5, 12, "c c c"),  # Separator between paragraphs also counts.
        (6, 12, "b b\n\nc c c"),  # Two complete paragraphs.
        (12, 7, "b b\n\nc c c"),  # Exact complete input limit.
        (12, 6, "c c c"),  # Drop the older paragraph first.
        (12, 3, ""),  # No room for the final separator.
    ],
)
def test_whole_overlap_budgets(
    configuration: EmbeddingConfiguration, overlap: int, remaining: int, expected: str
) -> None:
    tokenizer = tiktoken.get_encoding(configuration.encoding)
    prefix = "عنوان المقال: س\n\n"
    capacity = 64 - len(tokenizer.encode_ordinary(prefix))
    first = " ".join(["a"] * (capacity - 7))
    last = " ".join(["d"] * (capacity - remaining))
    html = f"<p>{first}</p><p>b b</p><p>c c c</p><p>{last}</p>"
    chunks = chunk_article(
        configuration=configuration,
        passages=extract_passages(html),
        article_title="س",
        settings=Settings(
            _env_file=None, chunk_size_tokens=64, chunk_overlap_tokens=overlap
        ),
    )
    assert [c.content for c in chunks] == [
        first + "\n\nb b\n\nc c c",
        expected + "\n\n" + last if expected else last,
    ]
    assert chunks[0].token_count == 64
    assert chunks[1].token_count <= 64


def test_article_64_paragraph_boundary(configuration: EmbeddingConfiguration) -> None:
    # Short reproduction of the opening fragment previously repeated by chunk 11.
    paragraph = (
        "ومن هنا يتبين أن التشابه لا ينفي الإحكام، ولا يعني أن الآيات المتشابهات "
        "غامضة أو غير قابلة للفهم. فالآيات المتشابهات داخلة في الإحكام الذي قرره "
        "الله لآيات الكتاب جميعها."
    )
    following = "وعندما قال تعالى: " + "نص " * 30
    html = f'<p dir="RTL">{paragraph}</p><p>{following}</p>'
    chunks = chunk_article(
        configuration=configuration,
        passages=extract_passages(html),
        article_title="الإحكام",
        settings=Settings(
            _env_file=None, chunk_size_tokens=150, chunk_overlap_tokens=64
        ),
    )
    assert [c.content for c in chunks] == [paragraph, following.strip()]
    assert chunks[1].start_offset == len(paragraph) + 2


@pytest.mark.parametrize("extra", [-1, 0, 1, 90])
def test_paragraph_with_breaks_and_section_prefix(
    configuration: EmbeddingConfiguration, extra: int
) -> None:
    tokenizer = tiktoken.get_encoding(configuration.encoding)
    prefix = "عنوان المقال: س\nالقسم: النور\n\n"
    first_line = "نور الحق"
    fixed = prefix + first_line + "\n\n"
    last_line = " ".join(["x"] * (64 - len(tokenizer.encode_ordinary(fixed)) + extra))
    paragraph = first_line + "\n\n" + last_line
    assert len(tokenizer.encode_ordinary(prefix + paragraph)) == 64 + extra
    intro = " ".join(["y"] * 25)
    html = (
        f"<h2>النور</h2><p>{intro}</p>"
        f"<p><strong>نور <i>الحق</i><br></strong><br>{last_line}</p>"
        "<h2>النور</h2><p>الخاتمة</p>"
    )
    passages = extract_passages(clean_article_html(html).html)
    assert [p.page_content for p in passages] == [
        "النور",
        intro,
        first_line,
        last_line,
        "النور",
        "الخاتمة",
    ]
    text = "\n\n".join(p.page_content for p in passages)
    start = text.index(paragraph)
    end = start + len(paragraph)
    settings = Settings(_env_file=None, chunk_size_tokens=64, chunk_overlap_tokens=32)
    chunks = chunk_article(
        configuration=configuration,
        passages=passages,
        article_title="س",
        settings=settings,
    )
    assert chunks == chunk_article(
        configuration=configuration,
        passages=passages,
        article_title="س",
        settings=settings,
    )
    assert chunks[-1].start_offset == end + 2
    covering = [c for c in chunks if c.start_offset < end and c.end_offset > start]
    if extra <= 0:
        assert [c.content for c in covering] == [paragraph]
    else:
        assert len(covering) > 1
        assert (
            "".join(
                text[max(c.start_offset, start) : min(c.end_offset, end)]
                for c in covering
            )
            == paragraph
        )
    for c in chunks:
        assert c.content == text[c.start_offset : c.end_offset]
        assert c.embedding_input == prefix + c.content
        assert len(tokenizer.encode_ordinary(c.embedding_input)) == c.token_count <= 64


@pytest.mark.parametrize("size,overlap", [(64, 0), (64, 63), (128, 32), (640, 64)])
def test_mixed_paragraph_coverage(
    configuration: EmbeddingConfiguration, size: int, overlap: int
) -> None:
    """Check source boundaries independently of passage metadata and grouping."""
    tokenizer = tiktoken.get_encoding(configuration.encoding)
    title = "دلالات النور"
    prefix = f"عنوان المقال: {title}\n\n"
    # Repeated text prevents substring search from identifying the right paragraph.
    paragraphs = [
        " ".join(["نُورٌ"] * words)
        for words in (1, 2, 4, 7, 15, 3, 90, 1, 2, 3, 240, 9, 5, 1, 3, 8, 12, 2)
    ]
    paragraphs[5] = "قال تعالى:\n\n﴿نُورٌ عَلَى نُورٍ﴾"
    paragraphs[7] = "أول\n\nثان\n\nثالث"
    paragraphs[10] = "بِ" * 500
    html = "".join("<p>" + p.replace("\n\n", "<br>") + "</p>" for p in paragraphs)
    text = "\n\n".join(paragraphs)
    chunks = _chunk_prepared_article(
        cleaned_html=clean_article_html(html).html,
        candidate=IndexingCandidate(
            817, ArticleSnapshot(17, title, datetime.now(UTC), None)
        ),
        settings=Settings(
            _env_file=None, chunk_size_tokens=size, chunk_overlap_tokens=overlap
        ),
        configuration=configuration,
    )
    previous = 0
    for index, chunk in enumerate(chunks):
        left, right = chunk.start_offset, chunk.end_offset
        assert (chunk.chunk_index, chunk.source_id, chunk.upstream_id) == (
            index,
            17,
            817,
        )
        assert 0 <= left < right <= len(text) and previous < right
        assert text[left:right] == chunk.content and not text[previous:left].strip()
        assert chunk.embedding_input == prefix + chunk.content
        assert (
            len(tokenizer.encode_ordinary(chunk.embedding_input))
            == chunk.token_count
            <= size
        )
        if left < previous:
            repeated = text[left:previous]
            assert len(tokenizer.encode_ordinary(repeated)) <= overlap
            assert chunks[index - 1].content.endswith(repeated)
        previous = right
    assert previous == len(text)

    start = 0
    for paragraph in paragraphs:
        end = start + len(paragraph)
        covering = [c for c in chunks if c.start_offset < end and c.end_offset > start]
        assert covering
        if len(tokenizer.encode_ordinary(prefix + paragraph)) <= size:
            assert all(
                c.start_offset <= start and c.end_offset >= end for c in covering
            )
        else:
            assert len(covering) > 1
            # Oversized pieces must reconstruct the paragraph exactly once.
            assert (
                "".join(
                    text[max(c.start_offset, start) : min(c.end_offset, end)]
                    for c in covering
                )
                == paragraph
            )
        start = end + 2


def test_resource_rules_control_sections_budget_and_replay(configuration):
    # A test resource shares article 17's IDs but only h3 starts a section.
    def prefix(*, section, content):
        return f"Topic 17 / {section or 'intro'}\n\n{content}"

    rules = ChunkRules(SourceType.TAG, prefix, frozenset({"h3"}))
    passages = extract_passages(
        "<h2>Opening</h2><p>First</p><h3>Light</h3><p>" + "word " * 60 + "</p>",
        heading_tags=rules.heading_tags,
        source_type=rules.source_type,
        source_id=17,
        upstream_id=817,
    )
    chunks = chunk_passages(
        configuration=configuration,
        passages=passages,
        rules=rules,
        chunk_size=20,
        chunk_overlap=2,
    )
    assert len(chunks) > 3
    assert chunks[0].content == "Opening\n\nFirst"
    assert chunks[0].section is None
    assert all(chunk.section == "Light" for chunk in chunks[1:])
    readable = "\n\n".join(p.page_content for p in passages)
    for chunk in chunks:
        assert (chunk.source_type, chunk.source_id, chunk.upstream_id) == (
            SourceType.TAG,
            17,
            817,
        )
        assert readable[chunk.start_offset : chunk.end_offset] == chunk.content
        assert chunk.embedding_input == prefix(
            section=chunk.section, content=chunk.content
        )
        assert chunk.token_count <= 20
        assert (
            checked_embedding_input(
                rules,
                configuration,
                section=chunk.section,
                content=chunk.content,
                tokens=chunk.token_count,
            )
            == chunk.embedding_input
        )
        assert (
            checked_embedding_input(
                rules,
                configuration,
                section=chunk.section,
                content=chunk.content,
                tokens=chunk.token_count + 1,
            )
            is None
        )

    with pytest.raises(ValueError, match="Unexpected passage source type"):
        chunk_passages(
            configuration=configuration,
            passages=passages,
            rules=replace(rules, source_type=SourceType.ARTICLE),
            chunk_size=20,
            chunk_overlap=2,
        )
