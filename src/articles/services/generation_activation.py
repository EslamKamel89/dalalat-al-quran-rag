from datetime import UTC, datetime

from sqlmodel import col, select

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
from src.articles.services.tokenization import article_chunk_rules
from src.articles.services.vector_storage import (
    lock_embedding_job,
    record_embedding_failure,
)
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.ingestion.models.jobs import IngestionJobItem, IngestionPhase
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.ingestion.services.embedding import EmbeddingWork
from src.ingestion.services.generations import validate_generation_chunks


async def activate_generation(
    session_factory: SessionFactory,
    job_id: int,
    configuration: EmbeddingConfiguration,
    work: EmbeddingWork[str],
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
            work.source_type != SourceType.ARTICLE
            or item is None
            or item.source_id != work.source_id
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
            or article.id != work.source_id
            or article.deleted_at is not None
            or article.name != work.context
            or article.last_ingestion_time != work.ingested_at
            or article.updated_at != work.version
            or article.indexing_status != ArticleIndexingStatus.CHUNKED
            or article.active_generation_id is not None
            or generation is None
            or generation.source_type != SourceType.ARTICLE
            or generation.source_id != work.source_id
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
                col(DocumentChunk.id) > work.chunk_id,
                DocumentChunk.source_id == work.source_id,
                DocumentChunk.source_type == SourceType.ARTICLE,
                col(DocumentChunk.source_version_at).is_not_distinct_from(work.version),
            )
            .limit(1)
        )
        if (await session.exec(later)).first() is not None:
            return
        if not await validate_generation_chunks(
            session,
            generation,
            configuration,
            work,
            article_chunk_rules(work.context, configuration.input_format_version),
            article.cleaned_html,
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
            expected_source_id=work.source_id,
        )
    pr(
        {"job_id": job_id, "generation_id": work.generation_id},
        "ArticleIngestion.activate_generation",
    )
