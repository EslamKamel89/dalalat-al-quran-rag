from collections.abc import Iterator
from dataclasses import dataclass

import regex
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.articles.services.passages import HEADING_TAGS, PASSAGE_SEPARATOR, get_metadata
from src.articles.services.tokenization import count_tokens
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.retrieval.repositories.embeddings import EmbeddingConfiguration


@dataclass(frozen=True, slots=True)
class ChunkRange:
    """A continuous range within the reconstructed readable article."""

    start_offset: int
    end_offset: int
    section: str | None


@dataclass(frozen=True, slots=True)
class ArticleChunk:
    chunk_index: int
    """
    Contains the original readable passage. For example
    يأتي الكتاب في بعض المواضع بمعنى الفرض والإلزام،
    ومن ذلك قوله تعالى كُتِبَ عَلَيْكُمُ الصِّيَامُ.
    """
    content: str
    """
    Contains the passage enriched with contextual information. For example
    عنوان المقال: دلالات كلمة الكتاب في القرآن الكريم
    القسم: الكتاب بمعنى الفرض

    يأتي الكتاب في بعض المواضع بمعنى الفرض والإلزام،
    ومن ذلك قوله تعالى كُتِبَ عَلَيْكُمُ الصِّيَامُ.
    """
    embedding_input: str
    token_count: int
    section: str | None
    start_offset: int
    end_offset: int
    source_id: int | None
    upstream_id: int | None


def build_embedding_input(
    *,
    input_format_version: str,
    article_title: str,
    section: str | None,
    content: str,
) -> str:
    """Construct the deterministic text submitted for embedding."""
    if input_format_version != "v1":
        raise ValueError("Unsupported embedding input format")
    # For article_title="الصيام" and section=None, v1 adds only the title
    # and two newlines before content. Both count toward the input budget.
    prefix = f"عنوان المقال: {article_title}"

    if section:
        prefix += f"\nالقسم: {section}"

    return f"{prefix}\n\n{content}"


def _split_long_word(
    *,
    encoding: str,
    content: str,
    available_tokens: int,
) -> list[str]:
    """Split uninterrupted text without separating Unicode grapheme clusters."""

    parts: list[str] = []
    current = ""
    for grapheme in regex.findall(r"\X", content):
        candidate = current + grapheme
        if count_tokens(candidate, encoding=encoding) <= available_tokens:
            current = candidate
            continue
        if current:
            parts.append(current)
        if count_tokens(grapheme, encoding=encoding) > available_tokens:
            raise ValueError("A single grapheme exceeds the available token budget")

        current = grapheme
    if current:
        parts.append(current)

    return parts


def _split_passage_text(
    *,
    encoding: str,
    content: str,
    available_tokens: int,
) -> list[str]:
    """Split oversized text at word boundaries while preserving source text."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=available_tokens,
        chunk_overlap=0,
        length_function=lambda text: count_tokens(text, encoding=encoding),
        separators=[" "],
        keep_separator="start",
        strip_whitespace=False,
    )
    pieces = splitter.split_text(content)
    parts: list[str] = []
    for piece in pieces:
        if count_tokens(piece, encoding=encoding) <= available_tokens:
            parts.append(piece)
            continue
        parts.extend(
            _split_long_word(
                encoding=encoding,
                content=piece,
                available_tokens=available_tokens,
            )
        )
    if "".join(parts) != content:
        raise ValueError("Passage splitting changed the original text")

    return parts


def _build_split_documents(
    *,
    configuration: EmbeddingConfiguration,
    passage: Document,
    parts: list[str],
    article_title: str,
    chunk_size: int,
) -> list[Document]:
    """Create split documents with exact source offsets and token counts."""
    metadata = get_metadata(passage)

    documents: list[Document] = []
    current_offset = metadata["start_offset"]

    for part in parts:
        embedding_input = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=article_title,
            section=metadata["section"],
            content=part,
        )
        if count_tokens(embedding_input, encoding=configuration.encoding) > chunk_size:
            raise ValueError(
                "Split passage exceeds the complete embedding token budget"
            )

        end_offset = current_offset + len(part)
        document = Document(
            page_content=part,
            metadata={
                **metadata,
                "start_offset": current_offset,
                "end_offset": end_offset,
                "token_count": count_tokens(part, encoding=configuration.encoding),
            },
        )

        documents.append(document)
        current_offset = end_offset

    if current_offset != metadata["end_offset"]:
        raise ValueError("Split passage offsets do not match the original passage")

    return documents


def _split_oversized_passage(
    *,
    configuration: EmbeddingConfiguration,
    passage: Document,
    article_title: str,
    chunk_size: int,
) -> list[Document]:
    """Split a passage only when its complete embedding input is oversized."""
    metadata = get_metadata(passage)
    section = metadata["section"]
    content = passage.page_content
    embedding_input = build_embedding_input(
        input_format_version=configuration.input_format_version,
        article_title=article_title,
        section=section,
        content=content,
    )
    if count_tokens(embedding_input, encoding=configuration.encoding) <= chunk_size:
        return [passage]

    prefix = build_embedding_input(
        input_format_version=configuration.input_format_version,
        article_title=article_title,
        section=section,
        content="",
    )
    available_tokens = chunk_size - count_tokens(
        prefix, encoding=configuration.encoding
    )
    if available_tokens <= 0:
        raise ValueError("Embedding prefix consumes the entire chunk token budget")
    parts = _split_passage_text(
        encoding=configuration.encoding,
        content=content,
        available_tokens=available_tokens,
    )
    return _build_split_documents(
        configuration=configuration,
        passage=passage,
        parts=parts,
        article_title=article_title,
        chunk_size=chunk_size,
    )


def _prepare_passage_groups(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    article_title: str,
    chunk_size: int,
) -> list[list[Document]]:
    """Group passages by explicit headings and split oversized passages."""
    groups: list[list[Document]] = []
    current_group: list[Document] = []
    for passage in passages:
        metadata = get_metadata(passage)
        if metadata["element_type"] in HEADING_TAGS and current_group:
            groups.append(current_group)
            current_group = []
        parts: list[Document] = _split_oversized_passage(
            configuration=configuration,
            passage=passage,
            article_title=article_title,
            chunk_size=chunk_size,
        )
        current_group.extend(parts)
    if current_group:
        groups.append(current_group)
    return groups


def _group_ranges(
    *,
    configuration: EmbeddingConfiguration,
    group: list[Document],
    text: str,
    article_title: str,
    limit: int,
    overlap: int,
) -> Iterator[tuple[int, int]]:
    """
    Greedily combine prepared passages within one section.
    Think of _group_ranges() as a sliding window over the article text.
    It expands the window until adding another passage would exceed 640
    tokens, then starts a new window with up to 64 tokens of overlap.
    """
    first = get_metadata(group[0])

    start = first["start_offset"]
    end = first["end_offset"]

    def fits(left: int, right: int) -> bool:
        """
        If I take the article text between these two character positions
        and add its embedding prefix, will it fit within 640 tokens?
        """
        embedding_input = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=article_title,
            section=first["section"],
            content=text[left:right],
        )

        return count_tokens(embedding_input, encoding=configuration.encoding) <= limit

    # Start from the second part because the first part already initializes
    # the current chunk and was validated during passage preparation.
    #
    # Example: group = [P0, P1, P2, P3]
    # Initialization: P0                  -> Already fits
    # Iteration 1:    P0 + P1             -> Does it fit?
    # Iteration 2:    P0 + P1 + P2        -> Does it fit?
    # Iteration 3:    P0 + P1 + P2 + P3   -> Does it fit?
    #
    # If adding a part exceeds the token budget, finalize the current
    # chunk and start a new one with the appropriate overlap.
    for part in group[1:]:
        metadata = get_metadata(part)
        next_end = metadata["end_offset"]

        if not fits(start, next_end):
            yield start, end

            new_start = metadata["start_offset"]

            if overlap:
                for match in regex.finditer(
                    r"(?<!\S)\S+",
                    text,
                    regex.REVERSE,
                    pos=start,
                    endpos=end,
                ):
                    left = match.start()

                    if (
                        count_tokens(text[left:end], encoding=configuration.encoding)
                        > overlap
                    ):
                        break

                    if fits(left, next_end):
                        new_start = left

            start = new_start

        end = next_end

    yield start, end


def _assemble_chunk_ranges(
    *,
    configuration: EmbeddingConfiguration,
    groups: list[list[Document]],
    article_text: str,
    article_title: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[ChunkRange]:
    """Assemble contiguous chunk ranges independently within each section."""
    ranges: list[ChunkRange] = []

    for group in groups:
        if not group:
            continue
        section = get_metadata(group[0])["section"]
        for start_offset, end_offset in _group_ranges(
            configuration=configuration,
            group=group,
            text=article_text,
            article_title=article_title,
            limit=chunk_size,
            overlap=chunk_overlap,
        ):
            ranges.append(
                ChunkRange(
                    start_offset=start_offset,
                    end_offset=end_offset,
                    section=section,
                )
            )
    return ranges


def _resolve_source_identity(
    passages: list[Document],
) -> tuple[int | None, int | None]:
    """Ensure all passages belong to the same article or identity-free draft."""
    first = get_metadata(passages[0])
    source_id = first.get("source_id")
    upstream_id = first.get("upstream_id")

    if (source_id is None) != (upstream_id is None):
        raise ValueError("Incomplete article source identity")
    for passage in passages:
        metadata = get_metadata(passage)
        if metadata.get("source_type") not in [None, "article"]:
            raise ValueError("Unexpected passage source type")
        if (
            metadata.get("source_id") != source_id
            or metadata.get("upstream_id") != upstream_id
        ):
            raise ValueError("Passages belong to different articles")

    return source_id, upstream_id


def _validate_chunk_range(
    *,
    encoding: str,
    chunk_range: ChunkRange,
    article_text: str,
    previous_end: int,
    chunk_overlap: int,
) -> None:
    start = chunk_range.start_offset
    end = chunk_range.end_offset

    if not 0 <= start < end <= len(article_text):
        raise ValueError("Chunk range exceeds article boundaries")

    if end <= previous_end:
        raise ValueError("Chunk range does not advance article coverage")

    if not article_text[start:end].strip():
        raise ValueError("Chunk contains no readable content")

    if start > previous_end:
        gap = article_text[previous_end:start]

        if gap.strip():
            raise ValueError("Chunk ranges omit readable article content")

    if start < previous_end:
        overlap_text = article_text[start:previous_end]
        overlap_tokens = count_tokens(overlap_text, encoding=encoding)

        if overlap_tokens > chunk_overlap:
            raise ValueError("Chunk overlap exceeds the configured token budget")


def _build_article_chunks(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    ranges: list[ChunkRange],
    article_text: str,
    article_title: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[ArticleChunk]:
    """Construct final chunks and validate their content and token budgets."""
    if not ranges:
        raise ValueError("Readable passages produced no chunk ranges")
    source_id, upstream_id = _resolve_source_identity(passages)
    chunks: list[ArticleChunk] = []
    previous_end = 0
    for chunk_index, chunk_range in enumerate(ranges):
        start = chunk_range.start_offset
        end = chunk_range.end_offset
        _validate_chunk_range(
            encoding=configuration.encoding,
            chunk_range=chunk_range,
            article_text=article_text,
            previous_end=previous_end,
            chunk_overlap=chunk_overlap,
        )
        content = article_text[start:end]
        embedding_input = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=article_title,
            section=chunk_range.section,
            content=content,
        )
        token_count = count_tokens(embedding_input, encoding=configuration.encoding)
        if token_count > chunk_size:
            raise ValueError(f"Chunk {chunk_index} exceeds the embedding token budget")
        chunk = ArticleChunk(
            chunk_index=chunk_index,
            content=content,
            embedding_input=embedding_input,
            token_count=token_count,
            section=chunk_range.section,
            start_offset=start,
            end_offset=end,
            source_id=source_id,
            upstream_id=upstream_id,
        )

        chunks.append(chunk)
        previous_end = end

    if article_text[previous_end:].strip():
        raise ValueError("Chunk ranges omit trailing article content")

    return chunks


def chunk_article(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    article_title: str,
    settings: Settings,
) -> list[ArticleChunk]:
    """Build token-aware article chunks with traceable source locations."""
    title = "ArticleChunking.chunk_article"
    pr(
        {
            "status": "started",
            "passage_count": len(passages),
            "chunk_size": settings.chunk_size_tokens,
            "chunk_overlap": settings.chunk_overlap_tokens,
        },
        title,
    )
    # A 640-token operational budget includes the prefix. Reject a model
    # capped at 512 before splitting instead of silently changing chunk sizes.
    chunk_size = settings.chunk_size_tokens
    if chunk_size > configuration.max_input_tokens:
        raise ValueError("Chunk size exceeds embedding model input limit")
    if not passages:
        return []
    chunk_overlap = settings.chunk_overlap_tokens
    if chunk_overlap >= chunk_size:
        raise ValueError("Chunk overlap must be smaller than chunk size")
    for passage in passages:
        get_metadata(passage)["token_count"] = count_tokens(
            passage.page_content, encoding=configuration.encoding
        )

    groups: list[list[Document]] = _prepare_passage_groups(
        configuration=configuration,
        passages=passages,
        article_title=article_title,
        chunk_size=chunk_size,
    )
    pr(
        {
            "status": "success",
            "original_passages": len(passages),
            "prepared_passages": sum(len(group) for group in groups),
            "group_count": len(groups),
        },
        "ArticleChunking.chunk_article.prepare_groups",
    )
    if settings.pr_debug:
        for index, group in enumerate(groups, start=1):
            rows = ["Part  Tag      Tokens   Start     End"]
            # A split paragraph keeps its tag but each part has its own [start, end) range.
            for number, part in enumerate(group, start=1):
                meta = get_metadata(part)
                rows.append(
                    f"{number:>4}  {meta['element_type']:<7}  {meta['token_count']:>6}"  # type: ignore
                    f"  {meta['start_offset']:>6}  {meta['end_offset']:>6}"
                )
            pr("\n".join(rows), f"{title}.prepare_groups · Group {index}/{len(groups)}")

    article_text = PASSAGE_SEPARATOR.join(passage.page_content for passage in passages)
    ranges: list[ChunkRange] = _assemble_chunk_ranges(
        configuration=configuration,
        groups=groups,
        article_text=article_text,
        article_title=article_title,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    pr(
        {
            "status": "success",
            "article_length": len(article_text),
            "group_count": len(groups),
            "chunk_count": len(ranges),
        },
        "ArticleChunking.chunk_article.assemble_ranges",
    )
    chunks: list[ArticleChunk] = _build_article_chunks(
        configuration=configuration,
        passages=passages,
        ranges=ranges,
        article_text=article_text,
        article_title=article_title,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    pr(
        {
            "status": "success",
            "passage_count": len(passages),
            "chunk_count": len(chunks),
            "total_tokens": sum(chunk.token_count for chunk in chunks),
            "max_tokens": max(
                (chunk.token_count for chunk in chunks),
                default=0,
            ),
        },
        title,
    )
    return chunks
