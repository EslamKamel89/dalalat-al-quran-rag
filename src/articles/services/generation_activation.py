from bisect import bisect_right
from datetime import UTC, datetime

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import (
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.repositories.articles import (
    get_article_for_update,
    lock_article_identity,
)
from src.articles.services.passages import (
    HEADING_TAGS,
    PASSAGE_SEPARATOR,
    extract_passages,
    get_metadata,
)
from src.articles.services.tokenization import build_embedding_input, count_tokens
from src.articles.services.vector_storage import (
    EmbeddingWork,
    has_valid_embedding,
    lock_embedding_job,
    record_embedding_failure,
)
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobItem, IngestionPhase
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


async def activate_generation(
    session_factory: SessionFactory,
    job_id: int,
    configuration: EmbeddingConfiguration,
    work: EmbeddingWork,
) -> None:
    """Commit the publication pointer, generation and item outcome together."""
    async with session_factory.begin() as session:
        local = await lock_embedding_job(session, job_id, configuration)
        item = await session.get(
            IngestionJobItem,
            (job_id, SourceType.ARTICLE, work.upstream_id),
            with_for_update=True,
        )
        if (
            item is None
            or item.source_id != work.article_id
            or item.is_missing
            or item.local_only != local
            or (item.action is None) != local
            or item.incompatible_generation_id is not None
            or item.failed_phase not in (None, IngestionPhase.EMBED)
        ):
            raise RuntimeError("Conflicting publication ownership")
        await lock_article_identity(session, work.upstream_id)
        article = await get_article_for_update(session, work.upstream_id)
        generation = await session.get(
            DocumentGeneration, work.generation_id, with_for_update=True
        )
        # A restored article 17 can retain version but never the old ingested_at.
        if (
            article is None
            or article.id != work.article_id
            or article.deleted_at is not None
            or article.name != work.title
            or article.last_ingestion_time != work.ingested_at
            or article.updated_at != work.version
            or article.indexing_status != ArticleIndexingStatus.CHUNKED
            or article.active_generation_id is not None
            or generation is None
            or generation.source_type != SourceType.ARTICLE
            or generation.source_id != work.article_id
            or generation.source_ingested_at != work.ingested_at
            or generation.source_version_at != work.version
            or generation.embedding_model_id != configuration.id
            or generation.status != DocumentGenerationStatus.BUILDING
            or generation.completed_at is not None
        ):
            await record_embedding_failure(session, job_id, work)
            return

        # A long generation may span windows. Validate once its last eligible
        # chunk has reached storage, including cached vectors on a retry.
        later = (
            select(DocumentChunk.id)
            .where(
                DocumentChunk.generation_id == work.generation_id,
                DocumentChunk.id > work.chunk_id,  # type: ignore
                DocumentChunk.source_id == work.article_id,
                DocumentChunk.source_type == SourceType.ARTICLE,
                col(DocumentChunk.source_version_at).is_not_distinct_from(work.version),
            )
            .limit(1)
        )
        if (await session.exec(later)).first() is not None:
            return
        if not await _validate_generation_chunks(
            session, generation, configuration, work, article.cleaned_html
        ):
            await record_embedding_failure(session, job_id, work)
            return
        # Generation 73 becomes visible at the same commit as article 17's INDEXED milestone.
        generation.status = DocumentGenerationStatus.COMPLETE
        generation.completed_at = datetime.now(UTC)
        article.active_generation_id = work.generation_id
        article.indexing_status = ArticleIndexingStatus.INDEXED
        await set_processing_item_failure(
            session,
            job_id=job_id,
            source_type=SourceType.ARTICLE,
            upstream_id=work.upstream_id,
            phase=IngestionPhase.EMBED,
            failed=False,
            expected_source_id=work.article_id,
        )
    pr(
        {"job_id": job_id, "generation_id": work.generation_id},
        "ArticleIngestion.activate_generation",
    )


async def _validate_generation_chunks(
    session: AsyncSession,
    generation: DocumentGeneration,
    configuration: EmbeddingConfiguration,
    work: EmbeddingWork,
    cleaned_html: str | None,
) -> bool:
    expected = generation.expected_chunk_count
    if expected <= 0 or generation.persisted_chunk_count != expected:
        return False
    # Filter only by generation so a foreign chunk cannot hide behind an ownership filter.
    chunks = (
        await session.exec(
            select(DocumentChunk)
            .where(DocumentChunk.generation_id == work.generation_id)
            .order_by(DocumentChunk.chunk_index)  # type: ignore
            .with_for_update()
        )
    ).all()
    candidate = next((c for c in chunks if c.id == work.chunk_id), None)
    if (
        len(chunks) != expected
        or candidate is None
        or candidate.chunk_index != work.chunk_index
        or candidate.content != work.content
        or candidate.section != work.section
        or candidate.token_count != work.tokens
    ):
        return False
    # Chunk 0 can change from نص to حق without changing its token count.
    # Rebuild the readable source once, independent of today's chunk size.
    passages = extract_passages(cleaned_html or "")
    readable = PASSAGE_SEPARATOR.join(p.page_content for p in passages)
    headings = [
        get_metadata(p)
        for p in passages
        if get_metadata(p)["element_type"] in HEADING_TAGS
    ]
    boundaries = [h["start_offset"] for h in headings]
    previous_end = 0
    for index, chunk in enumerate(chunks):
        if (
            chunk.chunk_index != index
            or chunk.source_type != SourceType.ARTICLE
            or chunk.source_id != work.article_id
            or chunk.source_version_at != work.version
            or not chunk.content.strip()
            or chunk.start_offset is None
            or chunk.start_offset < 0
            or chunk.end_offset != chunk.start_offset + len(chunk.content)
            or chunk.end_offset <= previous_end  # type: ignore
            or readable[previous_end : chunk.start_offset].strip()
            or readable[chunk.start_offset : chunk.end_offset] != chunk.content
        ):
            return False
        section = bisect_right(boundaries, chunk.start_offset)
        if (
            section < len(boundaries) and boundaries[section] < chunk.end_offset  # type: ignore
        ) or chunk.section != (headings[section - 1]["section"] if section else None):
            return False
        previous_end = chunk.end_offset
        text = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=work.title,
            section=chunk.section,
            content=chunk.content,
        )
        if (
            chunk.token_count != count_tokens(text, encoding=configuration.encoding)
            or chunk.token_count > configuration.max_input_tokens  # type: ignore
            or not await has_valid_embedding(session, chunk.id, configuration)  # type: ignore
        ):
            return False
    return not readable[previous_end:].strip()
