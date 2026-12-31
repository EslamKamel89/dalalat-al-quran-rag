"""Check complete source coverage before publishing a generation."""

from bisect import bisect_right

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import DocumentChunk, DocumentGeneration
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.ingestion.services.chunk_rules import ChunkRules
from src.ingestion.services.embedding import (
    EmbeddingWork,
    checked_embedding_input,
    has_valid_embedding,
    lock_chunk_embedding,
)
from src.ingestion.services.passages import (
    PASSAGE_SEPARATOR,
    extract_passages,
    get_metadata,
)


async def validate_generation_chunks[
    Context
](
    session: AsyncSession,
    generation: DocumentGeneration,
    configuration: EmbeddingConfiguration,
    work: EmbeddingWork[Context],
    rules: ChunkRules,
    cleaned_html: str | None,
) -> bool:
    if (
        generation.id != work.generation_id
        or generation.source_type != rules.source_type
        or work.source_type != rules.source_type
        or generation.source_id != work.source_id
    ):
        return False
    expected = generation.expected_chunk_count
    if expected <= 0 or generation.persisted_chunk_count != expected:
        return False
    # Filter only by generation so a foreign chunk cannot hide behind an ownership filter.
    chunks = (
        await session.exec(
            select(DocumentChunk)
            .where(DocumentChunk.generation_id == work.generation_id)
            .order_by(col(DocumentChunk.chunk_index))
            .with_for_update()
        )
    ).all()
    if len(chunks) != expected or not 0 <= work.chunk_index < expected:
        return False
    candidate = chunks[work.chunk_index]
    if (
        candidate.id != work.chunk_id
        or candidate.content != work.content
        or candidate.section != work.section
        or candidate.token_count != work.tokens
    ):
        return False
    # Chunk 0 can change from نص to حق without changing its token count.
    # Rebuild the readable source once, independent of today's chunk size.
    passages = extract_passages(cleaned_html or "", heading_tags=rules.heading_tags)
    readable = PASSAGE_SEPARATOR.join(p.page_content for p in passages)
    metadata = (get_metadata(p) for p in passages)
    headings = [m for m in metadata if m["element_type"] in rules.heading_tags]
    boundaries = [h["start_offset"] for h in headings]
    previous_end = 0
    for index, chunk in enumerate(chunks):
        if (
            chunk.chunk_index != index
            or chunk.source_type != work.source_type
            or chunk.source_id != work.source_id
            or chunk.source_version_at != work.version
            or chunk.id is None
            or chunk.end_offset is None
            or chunk.start_offset is None
            or chunk.start_offset < 0
            or chunk.end_offset != chunk.start_offset + len(chunk.content)
            or chunk.end_offset <= previous_end
            or readable[previous_end : chunk.start_offset].strip()
            or readable[chunk.start_offset : chunk.end_offset] != chunk.content
        ):
            return False
        section = bisect_right(boundaries, chunk.start_offset)
        if (
            section < len(boundaries) and boundaries[section] < chunk.end_offset
        ) or chunk.section != (headings[section - 1]["section"] if section else None):
            return False
        previous_end = chunk.end_offset
        text = checked_embedding_input(
            rules,
            configuration,
            section=chunk.section,
            content=chunk.content,
            tokens=chunk.token_count,
        )
        if text is None:
            return False
        existing = await lock_chunk_embedding(session, chunk.id, configuration)
        if not has_valid_embedding(existing, configuration):
            return False
    return not readable[previous_end:].strip()
