"""Pin the job's embedding model and report incompatible local generations."""

from src.articles.models.storage import SourceType
from src.articles.repositories.generations import get_incompatible_builds
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobItem, IngestionMode, IngestionPhase
from src.ingestion.repositories.jobs import get_ingestion_job
from src.ingestion.services.job_lifecycle import check_cancellation, is_phase_active
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    resolve_embedding_configuration,
)


async def pin_embedding_configuration(
    session_factory: SessionFactory,
    *,
    job_id: int,
    phase: IngestionPhase,
    settings: Settings,
) -> EmbeddingConfiguration:
    """Serialize first selection and recover an existing pin independently of settings."""
    async with session_factory.begin() as session:
        job = await get_ingestion_job(session, job_id)
        if phase not in (
            IngestionPhase.CHUNK,
            IngestionPhase.EMBED,
        ) or not is_phase_active(job, phase):
            raise RuntimeError("Job cannot select an embedding configuration")
        # FULL job 42 must carry the CHUNK pin into EMBED. Never substitute
        # today's selector for a missing historical pin.
        if job.embedding_model_id is None:
            if phase == IngestionPhase.EMBED and job.mode != IngestionMode.EMBED_ONLY:
                raise RuntimeError("Missing chunking configuration pin")
            configuration = await resolve_embedding_configuration(
                session, selector=settings.active_embedding_model
            )
            job.embedding_model_id = configuration.id
        else:
            configuration = await resolve_embedding_configuration(
                session, model_id=job.embedding_model_id
            )
        if (
            phase == IngestionPhase.CHUNK
            and settings.chunk_size_tokens > configuration.max_input_tokens
        ):
            raise ValueError("Chunk size exceeds embedding model input limit")

    pr(
        {"job_id": job_id, "embedding_model_id": configuration.id},
        "ArticleIngestion.pin_embedding_configuration",
    )
    return configuration


async def report_incompatible_builds(
    session_factory: SessionFactory,
    *,
    job_id: int,
    configuration: EmbeddingConfiguration,
    batch_size: int,
) -> None:
    """Snapshot current mismatched builds for an independent embedding job."""
    if batch_size < 1:
        raise ValueError("Expected a positive batch size")
    after_id = None
    while True:
        async with session_factory.begin() as session:
            job = await get_ingestion_job(session, job_id)
            if (
                job.mode != IngestionMode.EMBED_ONLY
                or not is_phase_active(job, IngestionPhase.EMBED)
                or job.embedding_model_id != configuration.id
            ):
                raise RuntimeError("Inactive or mismatched embedding job")
            # Job 43 keeps the previous batch of local items. Stop before reading more.
            check_cancellation(job)
            rows = await get_incompatible_builds(
                session, model_id=configuration.id, after_id=after_id, limit=batch_size
            )
            if not rows:
                return
            for article_id, upstream_id, title, generation_id in rows:
                # Job 43 selects model 3. Article 17's generation 73 used model 2.
                # Keep the historical mismatch even after the article changes.
                key = (job_id, SourceType.ARTICLE, upstream_id)
                item = await session.get(IngestionJobItem, key, with_for_update=True)
                if item is None:
                    session.add(
                        IngestionJobItem(
                            job_id=job_id,
                            source_type=SourceType.ARTICLE,
                            upstream_id=upstream_id,
                            source_id=article_id,
                            title=title,
                            local_only=True,
                            failed=True,
                            failed_phase=IngestionPhase.EMBED,
                            incompatible_generation_id=generation_id,
                        )
                    )
                elif (
                    item.source_id != article_id
                    or item.incompatible_generation_id != generation_id
                ):
                    raise RuntimeError("Conflicting local embedding history")
            after_id = rows[-1][0]
        pr(
            {"job_id": job_id, "incompatible": len(rows)},
            "ArticleIngestion.report_incompatible_builds",
        )
