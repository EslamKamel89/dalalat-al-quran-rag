import asyncio
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
import tiktoken
from sqlmodel import select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.repositories.articles import get_article_by_upstream_id
from src.articles.repositories.generations import get_generation_chunks
from src.articles.services import chunk_processing
from src.articles.services.scan_reports import get_article_scan_result
from src.ingestion.services.passages import extract_passages
from src.articles.tests.ingestion.ioqs import pages, record
from src.core.config.settings import Settings
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.services import ingestion
from src.ingestion.tests import helpers
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.models.embeddings import ChunkEmbedding


@pytest.fixture
def chunk_run(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("CHUNK_ONLY reached the provider phase")

    monkeypatch.setattr(ingestion, "embed_articles", forbidden)

    async def invoke(sessions, records, size=64):
        responses = pages(records)

        async def send(self, request, **kwargs):
            assert request.url.host == "ioqs.org"
            return httpx.Response(200, json=responses.pop(0), request=request)

        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        settings = Settings(
            _env_file=None,
            ioqs_page_size=2,
            indexing_batch_size=1,
            chunk_size_tokens=size,
            chunk_overlap_tokens=8,
            openai_api_key=None,
        )
        job_id = await helpers.run_ingestion(
            sessions, settings=settings, mode=IngestionMode.CHUNK_ONLY
        )
        assert not responses
        async with sessions() as session:
            job = await session.get(IngestionJob, job_id)
            assert (
                job.status == IngestionJobStatus.COMPLETED
                and job.phase == IngestionPhase.CHUNK
            )
            assert job.inventory_complete and job.embedding_model_id
            assert not (await session.exec(select(ChunkEmbedding))).all()
            assert all(
                a.active_generation_id is None
                for a in (await session.exec(select(Article))).all()
            )
        return job

    return invoke


def test_chunk_only_persistence_and_retry(database, chunk_run):
    run, sessions = database
    records = [
        record(17, name="عنوان طويل " * 16),
        record(18, description="<p>...</p>"),
        record(
            19,
            description="<script>unsafe()</script><h2>الصيام</h2>"
            + "<p>كُتِبَ عَلَيْكُمُ الصِّيَامُ</p>" * 8,
        ),
    ]

    async def verify():
        first = await chunk_run(sessions, records)
        history = await get_article_scan_result(sessions, first.id)
        assert history.failed == 1 and history.inserted == 3
        async with sessions() as session:
            failed = await get_article_by_upstream_id(session, 17)
            assert (
                failed.indexing_status == ArticleIndexingStatus.CLEANED
                and failed.cleaned_html
            )
            item = await session.get(
                IngestionJobItem, (first.id, SourceType.ARTICLE, 17)
            )
            assert item.failed and item.failed_phase == IngestionPhase.CHUNK
            assert (
                await get_article_by_upstream_id(session, 18)
            ).indexing_status == ArticleIndexingStatus.SKIPPED
            a = await get_article_by_upstream_id(session, 19)
            assert a.indexing_status == ArticleIndexingStatus.CHUNKED
            generation = (await session.exec(select(DocumentGeneration))).one()
            assert (
                generation.source_id == a.id
                and generation.source_type == SourceType.ARTICLE
            )
            assert generation.source_version_at == a.updated_at
            assert generation.source_ingested_at == a.last_ingestion_time
            assert generation.embedding_model_id == first.embedding_model_id
            assert (
                generation.status == DocumentGenerationStatus.BUILDING
                and generation.completed_at is None
            )
            chunks = await get_generation_chunks(session, generation.id)
            assert (
                len(chunks)
                == generation.persisted_chunk_count
                == generation.expected_chunk_count
                > 1
            )
            text = "\n\n".join(p.page_content for p in extract_passages(a.cleaned_html))
            tokenizer = tiktoken.get_encoding("cl100k_base")
            for index, chunk in enumerate(chunks):
                assert (
                    chunk.chunk_index == index
                    and chunk.source_version_at == a.updated_at
                )
                assert chunk.source_id == a.id and chunk.generation_id == generation.id
                assert chunk.section == "الصيام" and "unsafe" not in chunk.content
                assert text[chunk.start_offset : chunk.end_offset] == chunk.content
                full = f"عنوان المقال: {a.name}\nالقسم: الصيام\n\n{chunk.content}"
                assert chunk.token_count == len(tokenizer.encode_ordinary(full)) <= 64
                assert "embedding_input" not in chunk.model_dump()

        # Increasing the budget lets unchanged article 17 retry without rebuilding 19.
        second = await chunk_run(sessions, records, size=640)
        report = await get_article_scan_result(sessions, second.id)
        assert report.unchanged == 3 and not report.failed
        await chunk_run(sessions, records, size=640)
        async with sessions() as session:
            generations = (await session.exec(select(DocumentGeneration))).all()
            assert len(generations) == 2 and {g.source_id for g in generations} == {
                failed.id,
                a.id,
            }
            assert (
                await session.get(Article, failed.id)
            ).indexing_status == ArticleIndexingStatus.CHUNKED
        assert await get_article_scan_result(sessions, first.id) == history

    run(verify())


@pytest.mark.parametrize(
    "change",
    [
        "version",
        "restored",
        "html",
        "deleted",
        "duplicate",
        "ownership",
        "pin",
        "rollback",
        "cancel",
    ],
)
def test_locked_chunk_writes(database, chunk_run, monkeypatch, change):
    run, sessions = database
    persist = chunk_processing._persist_chunk_result
    update = chunk_processing.set_processing_item_failure

    async def intercept(factory, **kwargs):
        if change == "duplicate":
            results = await asyncio.gather(
                persist(factory, **kwargs), persist(factory, **kwargs)
            )
            assert sorted(results) == [False, True]
            return True
        if change == "ownership":
            chunks = kwargs["chunks"]
            chunks[-1] = replace(chunks[-1], source_id=99999)
        if change == "pin":
            kwargs["configuration"] = replace(kwargs["configuration"], id=-1)
        async with sessions.begin() as session:
            a = await get_article_by_upstream_id(session, 17)
            if change == "version":
                a.updated_at += timedelta(seconds=1)
            elif change == "restored":
                a.last_ingestion_time += timedelta(seconds=1)
            elif change == "html":
                a.cleaned_html = "<p>جديد</p>"
            elif change == "deleted":
                a.deleted_at = a.last_ingestion_time
        return await persist(factory, **kwargs)

    async def interrupt(session, **kwargs):
        await update(session, **kwargs)
        if kwargs["phase"] == IngestionPhase.CHUNK:
            await session.flush()
            assert (await session.exec(select(DocumentChunk))).first()
            if change == "cancel":
                raise asyncio.CancelledError
            raise RuntimeError("injected rollback")

    monkeypatch.setattr(chunk_processing, "_persist_chunk_result", intercept)
    if change in ("rollback", "cancel"):
        monkeypatch.setattr(chunk_processing, "set_processing_item_failure", interrupt)

    async def verify():
        errors = {
            "pin": RuntimeError,
            "ownership": ValueError,
            "rollback": RuntimeError,
            "cancel": asyncio.CancelledError,
        }
        records = [record(17)]
        if change in errors:
            with pytest.raises(errors[change]):
                await chunk_run(sessions, records)
        else:
            await chunk_run(sessions, records)
        async with sessions() as session:
            job = (await session.exec(select(IngestionJob))).one()
            assert job.status == (
                IngestionJobStatus.FAILED
                if change in errors
                else IngestionJobStatus.COMPLETED
            )
            article = await get_article_by_upstream_id(session, 17)
            assert article.active_generation_id is None
            assert article.indexing_status == (
                ArticleIndexingStatus.CHUNKED
                if change == "duplicate"
                else ArticleIndexingStatus.CLEANED
            )
            for model in (DocumentGeneration, DocumentChunk):
                assert len((await session.exec(select(model))).all()) == int(
                    change == "duplicate"
                )
            assert not (await session.exec(select(IngestionJobItem))).one().failed

    run(verify())


def test_build_retirement_and_restoration(database, chunk_run):
    run, sessions = database

    async def verify():
        await chunk_run(sessions, [record(17)])
        async with sessions() as session:
            original = (await session.exec(select(DocumentGeneration))).one()
        await chunk_run(sessions, [record(17, deleted_at="2021-01-01T00:00:00Z")])
        async with sessions() as session:
            assert not await get_generation_chunks(session, original.id)
            assert (
                await session.get(DocumentGeneration, original.id)
            ).status == DocumentGenerationStatus.RETIRED
        await chunk_run(sessions, [record(17)])
        async with sessions() as session:
            restored = (
                await session.exec(
                    select(DocumentGeneration).where(
                        DocumentGeneration.status == DocumentGenerationStatus.BUILDING
                    )
                )
            ).one()
            assert (
                restored.id != original.id
                and restored.source_version_at == original.source_version_at
            )
            assert restored.source_ingested_at > original.source_ingested_at
        await chunk_run(
            sessions,
            [record(17, updated_at="2099-01-01T00:00:00Z", description="<p>تحديث</p>")],
        )
        async with sessions() as session:
            assert not await get_generation_chunks(session, restored.id)
            assert (await session.exec(select(DocumentChunk))).one().content == "تحديث"

    run(verify())
