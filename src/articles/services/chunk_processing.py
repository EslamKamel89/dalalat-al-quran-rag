from datetime import UTC, datetime

from bs4.exceptions import ParserRejectedMarkup
from langchain_core.documents import Document
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import (
    Article,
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
from src.articles.repositories.indexing import (
    IndexingCandidate,
    get_indexing_candidates,
)
from src.articles.services.chunking import ArticleChunk, chunk_article
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    validate_article_snapshot,
)
from src.articles.services.passages import extract_passages, get_metadata
from src.articles.services.preparation import load_article_for_indexing
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.ingestion.repositories.jobs import get_article_job
from src.ingestion.services.job_lifecycle import check_phase_entry, is_phase_active
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


async def chunk_articles(
    session_factory: SessionFactory,
    *,
    job_id: int,
    settings: Settings,
    configuration: EmbeddingConfiguration,
) -> None:
    """Build inactive generations during run_ingestion's CHUNK phase."""
    after_article_id = None
    while True:
        # Job 42 includes unchanged CLEANED article 17, but not SKIPPED 18.
        async with session_factory.begin() as session:
            await _require_chunking(session, job_id, configuration)
            candidates = await get_indexing_candidates(
                session,
                job_id=job_id,
                after_article_id=after_article_id,
                limit=settings.indexing_batch_size,
                milestone=ArticleIndexingStatus.CLEANED,
            )
        if not candidates:
            return

        for candidate in candidates:
            # If job 42 is cancelled while storing article 17, its chunks commit
            # together. Stop before loading article 19 from the same batch.
            await check_phase_entry(
                session_factory, job_id=job_id, phase=IngestionPhase.CHUNK
            )
            article = await load_article_for_indexing(
                session_factory, candidate, milestone=ArticleIndexingStatus.CLEANED
            )
            if article is None:
                continue
            # Split the stored HTML after closing the read transaction. An oversized
            # prefix on article 17 must not block the rest of job 42.
            try:
                chunks = _chunk_prepared_article(
                    cleaned_html=article.cleaned_html or "",
                    candidate=candidate,
                    settings=settings,
                    configuration=configuration,
                )
            except (ValueError, ParserRejectedMarkup) as exc:
                chunks = None
                pr(
                    {
                        "job_id": job_id,
                        "article_id": article.id,
                        "error_type": type(exc).__name__,
                    },
                    "ArticleIndex.chunk_articles.content_error",
                )

            persisted = await _persist_chunk_result(
                session_factory,
                job_id=job_id,
                candidate=candidate,
                loaded=article,
                configuration=configuration,
                chunks=chunks,
            )
            pr(
                {
                    "job_id": job_id,
                    "article_id": article.id,
                    "persisted": persisted,
                    "chunk_count": len(chunks) if chunks else 0,
                },
                "ArticleIndex.chunk_articles",
            )
        # The next page starts after 17 even if its milestone stayed CLEANED.
        after_article_id = candidates[-1].snapshot.article_id


async def _require_chunking(
    session: AsyncSession, job_id: int, configuration: EmbeddingConfiguration
) -> None:
    job = await get_article_job(session, job_id)
    if (
        not is_phase_active(job, IngestionPhase.CHUNK)
        or job.embedding_model_id != configuration.id
    ):
        raise RuntimeError("Inactive chunking job or mismatched model pin")


def _chunk_prepared_article(
    *,
    cleaned_html: str,
    candidate: IndexingCandidate,
    settings: Settings,
    configuration: EmbeddingConfiguration,
) -> list[ArticleChunk]:
    """Build chunks from the sanitized HTML supplied by the chunking pass."""
    passages: list[Document] = extract_passages(cleaned_html)
    if not passages:
        raise ValueError("Indexable article produced no readable passages")
    for passage in passages:
        get_metadata(passage).update(
            {
                "source_type": SourceType.ARTICLE.value,
                "source_id": candidate.snapshot.article_id,
                "upstream_id": candidate.upstream_id,
            }
        )
    pr(
        {
            "status": "success",
            "article_id": candidate.snapshot.article_id,
            "upstream_id": candidate.upstream_id,
            "passage_count": len(passages),
        },
        "ArticleIndex.chunk_prepared_article.extract_passages",
    )
    chunks = chunk_article(
        passages=passages,
        article_title=candidate.snapshot.title,
        settings=settings,
        configuration=configuration,
    )
    if not chunks:
        raise ValueError("Indexable article produced no chunks")
    pr(
        {
            "status": "success",
            "article_id": candidate.snapshot.article_id,
            "upstream_id": candidate.upstream_id,
            "passage_count": len(passages),
            "chunk_count": len(chunks),
        },
        "ArticleIndex.chunk_prepared_article.chunk_article",
    )
    return chunks


async def _persist_chunk_result(
    session_factory: SessionFactory,
    *,
    job_id: int,
    candidate: IndexingCandidate,
    loaded: Article,
    configuration: EmbeddingConfiguration,
    chunks: list[ArticleChunk] | None,
) -> bool:
    """Commit one build or one content failure only while the source is current."""
    async with session_factory.begin() as session:
        await _require_chunking(session, job_id, configuration)
        await lock_article_identity(session, candidate.upstream_id)
        article = await get_article_for_update(session, candidate.upstream_id)
        if article is None:
            return False
        try:
            validate_article_snapshot(article, candidate.snapshot)
        except ArticleSnapshotConflict:
            return False

        # Restoration can reuse updated_at. The snapshot above also checks
        # last_ingestion_time, while a duplicate finisher sees CHUNKED here.
        if (
            article.deleted_at is not None
            or article.indexing_status != ArticleIndexingStatus.CLEANED
            or article.updated_at != loaded.updated_at
            or article.cleaned_html != loaded.cleaned_html
        ):
            return False
        if article.active_generation_id is not None:
            raise RuntimeError("Cannot chunk an article with an active generation")

        if chunks is not None:
            await _store_chunk_generation(session, article, configuration, chunks)
            article.indexing_status = ArticleIndexingStatus.CHUNKED
        # No chunks after a content error means article 17 stays CLEANED.
        # The item update verifies the job observation before this transaction commits.
        await set_processing_item_failure(
            session,
            job_id=job_id,
            source_type=SourceType.ARTICLE,
            upstream_id=candidate.upstream_id,
            phase=IngestionPhase.CHUNK,
            failed=chunks is None,
            expected_source_id=candidate.snapshot.article_id,
        )
    return True


async def _store_chunk_generation(
    session: AsyncSession,
    article: Article,
    configuration: EmbeddingConfiguration,
    chunks: list[ArticleChunk],
) -> None:
    if article.id is None or not chunks:
        raise ValueError("Expected a persisted article and nonempty chunk list")
    # Generation 73 holds article 17's current local and upstream versions.
    # Only a later publication transaction may assign active_generation_id.
    generation = DocumentGeneration(
        source_type=SourceType.ARTICLE,
        source_id=article.id,
        source_version_at=article.updated_at,
        source_ingested_at=article.last_ingestion_time,
        embedding_model_id=configuration.id,
        status=DocumentGenerationStatus.BUILDING,
        expected_chunk_count=len(chunks),
        persisted_chunk_count=0,
        created_at=datetime.now(UTC),
    )
    session.add(generation)
    await session.flush()
    if generation.id is None:
        raise RuntimeError("Missing generation ID")
    for index, chunk in enumerate(chunks):
        if (
            chunk.source_id != article.id
            or chunk.upstream_id != article.upstream_id
            or chunk.chunk_index != index
        ):
            raise ValueError("Unexpected chunk ownership or order")
        # chunk.content preserves citation text. Only token_count includes the prefix.
        session.add(
            DocumentChunk(
                generation_id=generation.id,
                source_type=SourceType.ARTICLE,
                source_id=article.id,
                source_version_at=article.updated_at,
                chunk_index=index,
                content=chunk.content,
                section=chunk.section,
                token_count=chunk.token_count,
                start_offset=chunk.start_offset,
                end_offset=chunk.end_offset,
            )
        )
    await session.flush()
    generation.persisted_chunk_count = len(chunks)
