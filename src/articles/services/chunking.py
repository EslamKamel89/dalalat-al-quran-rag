from dataclasses import dataclass

from langchain_core.documents import Document

from src.articles.services.chunk_ranges import ChunkRange, assemble_chunk_ranges
from src.articles.services.passage_splitting import prepare_passage_groups
from src.articles.services.passages import PASSAGE_SEPARATOR, get_metadata
from src.articles.services.tokenization import build_embedding_input, count_tokens
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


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

    groups: list[list[Document]] = prepare_passage_groups(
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
    ranges: list[ChunkRange] = assemble_chunk_ranges(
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
