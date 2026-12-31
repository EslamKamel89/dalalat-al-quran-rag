from dataclasses import dataclass

from langchain_core.documents import Document

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.ingestion.services.chunk_ranges import ChunkRange, assemble_chunk_ranges
from src.ingestion.services.chunk_rules import ChunkRules
from src.ingestion.services.passage_splitting import prepare_passage_groups
from src.ingestion.services.passages import PASSAGE_SEPARATOR, get_metadata
from src.ingestion.services.tokenization import count_tokens


@dataclass(frozen=True, slots=True)
class ResourceChunk:
    source_type: SourceType
    chunk_index: int
    content: str
    embedding_input: str
    token_count: int
    section: str | None
    start_offset: int
    end_offset: int
    source_id: int | None
    upstream_id: int | None


def chunk_passages(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    rules: ChunkRules,
    chunk_size: int,
    chunk_overlap: int,
    debug: bool = False,
) -> list[ResourceChunk]:
    """Build token-aware chunks with traceable source locations."""
    title = "Ingestion.chunk_passages"
    pr(
        {
            "status": "started",
            "passage_count": len(passages),
            "chunk_size": chunk_size,
            "chunk_overlap": chunk_overlap,
        },
        title,
    )
    # A 640-token operational budget includes the prefix. Reject a model
    # capped at 512 before splitting instead of silently changing chunk sizes.
    if chunk_size > configuration.max_input_tokens:
        raise ValueError("Chunk size exceeds embedding model input limit")
    if not passages:
        return []
    if chunk_overlap >= chunk_size:
        raise ValueError("Chunk overlap must be smaller than chunk size")

    # Measure complete paragraphs during preparation. Citation offsets still
    # use the original lines, including the two newlines at each break.
    groups: list[list[Document]] = prepare_passage_groups(
        configuration=configuration,
        passages=passages,
        rules=rules,
        chunk_size=chunk_size,
    )
    pr(
        {
            "status": "success",
            "original_passages": len(passages),
            "prepared_passages": sum(len(group) for group in groups),
            "group_count": len(groups),
        },
        "Ingestion.chunk_passages.prepare_groups",
    )
    if debug:
        for index, group in enumerate(groups, start=1):
            rows = ["Part  Tag      Tokens   Start     End"]
            # A split paragraph keeps its tag but each part has its own [start, end) range.
            for number, part in enumerate(group, start=1):
                meta = get_metadata(part)
                rows.append(
                    f"{number:>4}  {meta['element_type']:<7}  {meta['token_count']:>6}"
                    f"  {meta['start_offset']:>6}  {meta['end_offset']:>6}"
                )
            pr("\n".join(rows), f"{title}.prepare_groups · Group {index}/{len(groups)}")

    readable_text = PASSAGE_SEPARATOR.join(passage.page_content for passage in passages)
    ranges: list[ChunkRange] = assemble_chunk_ranges(
        configuration=configuration,
        groups=groups,
        readable_text=readable_text,
        rules=rules,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    pr(
        {
            "status": "success",
            "text_length": len(readable_text),
            "group_count": len(groups),
            "chunk_count": len(ranges),
        },
        "Ingestion.chunk_passages.assemble_ranges",
    )
    chunks: list[ResourceChunk] = _build_chunks(
        configuration=configuration,
        passages=passages,
        ranges=ranges,
        readable_text=readable_text,
        rules=rules,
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


def _build_chunks(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    ranges: list[ChunkRange],
    readable_text: str,
    rules: ChunkRules,
    chunk_size: int,
    chunk_overlap: int,
) -> list[ResourceChunk]:
    """Construct final chunks and validate their content and token budgets."""
    if not ranges:
        raise ValueError("Readable passages produced no chunk ranges")
    source_id, upstream_id = _resolve_source_identity(passages, rules.source_type)
    chunks: list[ResourceChunk] = []
    previous_end = 0
    for chunk_index, chunk_range in enumerate(ranges):
        start = chunk_range.start_offset
        end = chunk_range.end_offset
        _validate_chunk_range(
            encoding=configuration.encoding,
            chunk_range=chunk_range,
            readable_text=readable_text,
            previous_end=previous_end,
            chunk_overlap=chunk_overlap,
        )
        content = readable_text[start:end]
        embedding_input = rules.build_input(
            section=chunk_range.section,
            content=content,
        )
        token_count = count_tokens(embedding_input, encoding=configuration.encoding)
        if token_count > chunk_size:
            raise ValueError(f"Chunk {chunk_index} exceeds the embedding token budget")
        chunk = ResourceChunk(
            source_type=rules.source_type,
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

    if readable_text[previous_end:].strip():
        raise ValueError("Chunk ranges omit trailing source content")

    return chunks


def _resolve_source_identity(
    passages: list[Document],
    source_type: SourceType,
) -> tuple[int | None, int | None]:
    """Ensure all passages belong to the same source or identity-free draft."""
    first = get_metadata(passages[0])
    source_id = first.get("source_id")
    upstream_id = first.get("upstream_id")

    if (source_id is None) != (upstream_id is None):
        raise ValueError("Incomplete source identity")
    for passage in passages:
        metadata = get_metadata(passage)
        if metadata.get("source_type") not in (None, source_type.value):
            raise ValueError("Unexpected passage source type")
        if (
            metadata.get("source_id") != source_id
            or metadata.get("upstream_id") != upstream_id
        ):
            raise ValueError(f"Passages belong to different {source_type.value}s")

    return source_id, upstream_id


def _validate_chunk_range(
    *,
    encoding: str,
    chunk_range: ChunkRange,
    readable_text: str,
    previous_end: int,
    chunk_overlap: int,
) -> None:
    start = chunk_range.start_offset
    end = chunk_range.end_offset

    if not 0 <= start < end <= len(readable_text):
        raise ValueError("Chunk range exceeds source boundaries")

    if end <= previous_end:
        raise ValueError("Chunk range does not advance source coverage")

    if not readable_text[start:end].strip():
        raise ValueError("Chunk contains no readable content")

    if start > previous_end:
        gap = readable_text[previous_end:start]

        if gap.strip():
            raise ValueError("Chunk ranges omit readable source content")

    if start < previous_end:
        overlap_text = readable_text[start:previous_end]
        overlap_tokens = count_tokens(overlap_text, encoding=encoding)

        if overlap_tokens > chunk_overlap:
            raise ValueError("Chunk overlap exceeds the configured token budget")
