"""One development-only article for inspecting the dashboard."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime

import httpx
from sqlmodel import select

from src.articles.clients.ioqs import IOQSArticleClient
from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.repositories.generations import get_generation_chunks
from src.articles.schemas.ioqs import IOQSArticle
from src.articles.services.chunk_processing import _store_chunk_generation
from src.articles.services.chunking import ArticleChunk, chunk_article
from src.articles.services.cleaning import clean_article_html
from src.articles.services.handler import ArticleHandler
from src.articles.services.lifecycle import MirrorAction
from src.articles.services.mirroring import apply_article_fields
from src.ingestion.services.passages import extract_passages
from src.core.config.settings import Settings, get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import require_idle_inventory
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    add_chunk_embedding,
    resolve_embedding_configuration,
)


async def seed_demo(settings: Settings) -> None:
    if settings.environment != "development":
        raise RuntimeError("The article demo is restricted to development.")
    started = datetime.now(UTC)
    engine = create_database_engine(settings)
    try:
        sessions = create_session_factory(engine)
        async with sessions() as session:
            model = await resolve_embedding_configuration(
                session, selector=settings.active_embedding_model
            )
        # Finish IOQS reads before taking the inventory lock for the single insert.
        record, html, chunks = await choose_article(settings, model)
        incoming = ArticleHandler().map_record(record)
        async with sessions.begin() as session:
            await require_idle_inventory(session)
            existing = select(Article.id).where(
                Article.upstream_id == incoming.upstream_id
            )
            if (await session.exec(existing)).first() is not None:
                raise ValueError(
                    f"IOQS article {incoming.upstream_id} already exists. Nothing changed."
                )

            article = Article(
                upstream_id=incoming.upstream_id,
                name=incoming.title,
                cleaned_html=html,
                last_ingestion_time=datetime.now(UTC),
                indexing_status=ArticleIndexingStatus.CLEANED,
            )
            apply_article_fields(article, incoming)
            session.add(article)
            await session.flush()
            if article.id is None:
                raise RuntimeError("A seeded article must have a persisted local ID")
            # IOQS 1753 now has local id 42. Only this new article owns the demo chunks.
            chunks = [
                replace(chunk, source_id=article.id, upstream_id=incoming.upstream_id)
                for chunk in chunks
            ]
            for failed in (True, False):
                if not failed:
                    started = datetime.now(UTC)
                await _store_chunk_generation(session, article, model, chunks)
                generation = (
                    await session.exec(
                        select(DocumentGeneration).where(
                            DocumentGeneration.source_type == SourceType.ARTICLE,
                            DocumentGeneration.source_id == article.id,
                            DocumentGeneration.status
                            == DocumentGenerationStatus.BUILDING,
                        )
                    )
                ).one()
                assert generation.id is not None
                stored = await get_generation_chunks(session, generation.id)
                if len(stored) != len(chunks):
                    raise RuntimeError("Incomplete demo generation")
                # Build 73 fails on the last vector. Build 74 embeds every chunk.
                for row in stored[:-1] if failed else stored:
                    # Synthetic unit vectors: chunk_index 1 gets [0, 1, 0, ...].
                    values = [0.0] * model.dimensions
                    values[row.chunk_index % model.dimensions] = 1.0
                    assert row.id is not None
                    await add_chunk_embedding(
                        session,
                        chunk_id=row.id,
                        embedding_model_id=model.id,
                        values=values,
                    )

                finished = datetime.now(UTC)
                if failed:
                    generation.status = DocumentGenerationStatus.FAILED
                else:
                    generation.status = DocumentGenerationStatus.COMPLETE
                    generation.completed_at = finished
                    article.active_generation_id = generation.id
                    article.indexing_status = ArticleIndexingStatus.INDEXED
                # The synthetic history covers just one example page, never the IOQS inventory.
                job = IngestionJob(
                    source_type=SourceType.ARTICLE,
                    mode=IngestionMode.FULL,
                    phase=IngestionPhase.EMBED,
                    status=(
                        IngestionJobStatus.FAILED
                        if failed
                        else IngestionJobStatus.COMPLETED
                    ),
                    page_size=1,
                    next_page=2,
                    expected_total=1,
                    inventory_complete=True,
                    embedding_model_id=model.id,
                    attempts=1,
                    created_at=started,
                    started_at=started,
                    finished_at=finished,
                )
                session.add(job)
                await session.flush()
                assert job.id is not None
                session.add(
                    IngestionJobItem(
                        job_id=job.id,
                        source_type=SourceType.ARTICLE,
                        source_id=article.id,
                        upstream_id=incoming.upstream_id,
                        title=incoming.title,
                        action=(
                            MirrorAction.INSERT if failed else MirrorAction.UNCHANGED
                        ),
                        failed=failed,
                        failed_phase=IngestionPhase.EMBED if failed else None,
                    )
                )
                await session.flush()
        pr(
            {"article_id": article.id, "job_id": job.id, "chunks": len(stored)},
            "ArticleDemo",
        )
        print(
            f"Seeded article {article.id} (IOQS {incoming.upstream_id}), active generation {generation.id}, "
            f"one failed and one complete build with {len(stored)} chunks each and synthetic vectors."
        )
    finally:
        await engine.dispose()


async def choose_article(
    settings: Settings, model: EmbeddingConfiguration
) -> tuple[IOQSArticle, str, list[ArticleChunk]]:
    """Prefer 3–5 natural chunks without scanning the entire upstream inventory."""
    best = None
    async with httpx.AsyncClient() as http:
        client = IOQSArticleClient(
            http, settings.model_copy(update={"ioqs_log_payload": False})
        )
        async for page in client.iter_pages():
            for incoming in page.data:
                if incoming.deleted_at is not None:
                    continue
                cleaned = clean_article_html(incoming.description)
                if not cleaned.indexable:
                    continue
                chunks = chunk_article(
                    configuration=model,
                    passages=extract_passages(cleaned.html),
                    article_title=incoming.name,
                    settings=settings,
                )
                # Keep a two-chunk fallback until a closer natural fit appears.
                if chunks and (
                    best is None or abs(len(chunks) - 4) < abs(len(best[2]) - 4)
                ):
                    best = incoming, cleaned.html, chunks
                    if 3 <= len(chunks) <= 5:
                        return best
            if page.current_page >= 3:
                break
    if best is None:
        raise ValueError("No indexable article found in the first three IOQS pages.")
    return best


if __name__ == "__main__":
    asyncio.run(seed_demo(get_settings()))
