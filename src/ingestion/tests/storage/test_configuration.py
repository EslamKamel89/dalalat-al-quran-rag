import asyncio
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlmodel import col, select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.services.scan_reports import get_article_scan_result
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.ingestion.services import (
    embedding_configuration,
    ingestion,
    job_lifecycle,
    jobs,
)
from src.ingestion.tests import helpers
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.models.embeddings import EmbeddingModel
from src.embeddings.repositories.embeddings import resolve_embedding_configuration


def test_registry_validation(database):
    run, sessions = database

    async def verify():
        async with sessions() as session:
            row = (
                await session.exec(
                    select(EmbeddingModel).where(
                        col(EmbeddingModel.configuration_key) == "openai-large-v1"
                    )
                )
            ).one()
            key = row.configuration_key
            valid = await resolve_embedding_configuration(session, selector=key)
            assert valid.id == row.id and valid.max_input_tokens == 8192
            with pytest.raises(FrozenInstanceError):
                valid.dimensions = 1
            with pytest.raises(LookupError):
                await resolve_embedding_configuration(session, selector="unknown")
            with pytest.raises(ValueError):
                await resolve_embedding_configuration(
                    session, selector=key, model_id=row.id
                )
            legacy = (
                await session.exec(
                    select(EmbeddingModel).where(
                        col(EmbeddingModel.configuration_key).is_(None),
                        col(EmbeddingModel.provider) == "openai",
                    )
                )
            ).one()
            with pytest.raises(ValueError):
                await resolve_embedding_configuration(session, model_id=legacy.id)
            bad = [
                ("provider", "unknown"),
                ("model_name", "unknown"),
                ("dimensions", 1536),
                ("version", " "),
                ("configuration", []),
                ("configuration", {}),
            ]
            for field, value in [
                ("encoding", "other"),
                ("input_format_version", "v2"),
                ("max_input_tokens", True),
                ("max_input_tokens", 8193),
                ("max_input_tokens", 0),
                ("max_input_tokens", "8192"),
            ]:
                bad.append(("configuration", {**row.configuration, field: value}))
            for name, value in bad:
                original = getattr(row, name)
                setattr(row, name, value)
                await session.flush()
                with pytest.raises(ValueError, match="Unsupported"):
                    await resolve_embedding_configuration(session, selector=key)
                setattr(row, name, original)
                await session.flush()
            await session.rollback()

    run(verify())


def test_serialized_pin_and_recovery(database, monkeypatch):
    run, sessions = database

    def forbidden(*args, **kwargs):
        pytest.fail("Registry selection opened an HTTP client")

    monkeypatch.setattr(httpx, "AsyncClient", forbidden)

    async def verify():
        job_id = await jobs.start_ingestion_job(
            sessions,
            mode=IngestionMode.FULL,
            initial_phase=IngestionPhase.SYNCHRONIZE,
            page_size=10,
        )
        async with sessions.begin() as session:
            job = await session.get(IngestionJob, job_id)
            job.phase = IngestionPhase.CHUNK
            job.inventory_complete = True
            alternate = EmbeddingModel(
                configuration_key="test-alternate",
                provider="openai",
                model_name="text-embedding-3-large",
                dimensions=3072,
                version="2",
                configuration={
                    "encoding": "cl100k_base",
                    "max_input_tokens": 1024,
                    "input_format_version": "v1",
                },
            )
            session.add(alternate)

        async def pin(key, size=640, phase=IngestionPhase.CHUNK):
            return await embedding_configuration.pin_embedding_configuration(
                sessions,
                job_id=job_id,
                phase=phase,
                settings=Settings(
                    _env_file=None,
                    active_embedding_model=key,
                    chunk_size_tokens=size,
                    openai_api_key=None,
                ),
            )

        try:
            with pytest.raises(LookupError):
                await pin("missing")
            with pytest.raises(ValueError, match="limit"):
                await pin("test-alternate", 1025)
            with pytest.raises(RuntimeError):
                await pin("test-alternate", phase=IngestionPhase.EMBED)
            async with sessions() as session:
                assert (
                    await session.get(IngestionJob, job_id)
                ).embedding_model_id is None
            first, second = await asyncio.gather(
                pin("openai-large-v1"), pin("test-alternate")
            )
            assert first == second
            async with sessions() as session:
                assert (
                    await session.get(IngestionJob, job_id)
                ).embedding_model_id == first.id
            await job_lifecycle.finish_processing_phase(
                sessions, job_id=job_id, phase=IngestionPhase.CHUNK
            )
            assert await pin("missing", phase=IngestionPhase.EMBED) == first
            await job_lifecycle.finish_processing_phase(
                sessions, job_id=job_id, phase=IngestionPhase.EMBED
            )
            with pytest.raises(RuntimeError):
                await pin("missing", phase=IngestionPhase.EMBED)
        finally:
            async with sessions.begin() as session:
                await session.delete(await session.get(IngestionJob, job_id))
                await session.delete(await session.get(EmbeddingModel, alternate.id))

    run(verify())


def test_embed_only_compatibility_history(database, monkeypatch):
    run, sessions = database
    settings = Settings(_env_file=None, indexing_batch_size=1, openai_api_key=None)
    now = datetime.now(UTC)

    async def verify():
        async with sessions.begin() as session:
            selected = await resolve_embedding_configuration(
                session, selector=settings.active_embedding_model
            )
            legacy = (
                await session.exec(
                    select(EmbeddingModel).where(
                        col(EmbeddingModel.configuration_key).is_(None),
                        col(EmbeddingModel.provider) == "openai",
                    )
                )
            ).one()
            builds = {}
            for i in range(1, 7):
                article = Article(
                    upstream_id=i,
                    name=f"مقال {i}",
                    last_ingestion_time=now,
                    indexing_status=ArticleIndexingStatus.CHUNKED,
                    deleted_at=now if i == 5 else None,
                )
                session.add(article)
                await session.flush()
                builds[i] = DocumentGeneration(
                    source_id=article.id,
                    source_type=SourceType.ARTICLE,
                    status=DocumentGenerationStatus.BUILDING,
                    created_at=now,
                    expected_chunk_count=1,
                    persisted_chunk_count=1,
                    source_ingested_at=now - timedelta(seconds=1) if i == 4 else now,
                    source_version_at=now if i == 6 else None,
                    embedding_model_id=(
                        selected.id if i == 3 else None if i == 2 else legacy.id
                    ),
                )
                session.add(builds[i])

        async def check(factory, *, job_id, settings, configuration, embed_batch):
            assert configuration == selected
            await embedding_configuration.report_incompatible_builds(
                factory, job_id=job_id, configuration=configuration, batch_size=1
            )
            async with sessions() as session:
                items = (await session.exec(select(IngestionJobItem))).all()
                assert len(items) == 2
                with pytest.raises(ValueError, match="separate job"):
                    await set_processing_item_failure(
                        session,
                        job_id=job_id,
                        source_type=SourceType.ARTICLE,
                        upstream_id=items[0].upstream_id,
                        phase=IngestionPhase.EMBED,
                        failed=False,
                        expected_source_id=items[0].source_id,
                    )
                assert all(
                    item.local_only and item.failed_phase == IngestionPhase.EMBED
                    for item in items
                )

        monkeypatch.setattr(ingestion, "embed_articles", check)
        job_id = await helpers.run_ingestion(
            sessions, settings=settings, mode=IngestionMode.EMBED_ONLY
        )
        report = await get_article_scan_result(sessions, job_id)
        assert not report.inventory_complete and report.observed == report.pages == 0
        assert report.failed == 2 and report.failed_items == report.local_items
        assert [item.incompatible_generation_id for item in report.local_items] == [
            builds[1].id,
            builds[2].id,
        ]
        async with sessions.begin() as session:
            for a in (await session.exec(select(Article))).all():
                assert a.indexing_status == ArticleIndexingStatus.CHUNKED
                a.name = "عنوان جديد"
        assert await get_article_scan_result(sessions, job_id) == report

    run(verify())
