import asyncio
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlmodel import col, select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.services import embedding, generation_activation, vector_storage
from src.articles.services.scan_reports import get_article_scan_result
from src.articles.services.tokenization import build_embedding_input
from src.ingestion.services.embedding import EmbeddingWork
from src.ingestion.services.tokenization import count_tokens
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
from src.embeddings.clients.embeddings import EmbeddingResult
from src.embeddings.models.embeddings import ChunkEmbedding


@pytest.fixture
def vector_run(monkeypatch):
    async def invoke(
        sessions, embed, mode=IngestionMode.EMBED_ONLY, count=4, records=None
    ):
        responses = (
            pages(records or [record(i) for i in range(17, 17 + count)])
            if mode != IngestionMode.EMBED_ONLY
            else []
        )

        async def send(self, request, **kwargs):
            assert request.url.host == "ioqs.org" and responses
            return httpx.Response(200, json=responses.pop(0), request=request)

        @asynccontextmanager
        async def phase(settings, configuration):
            yield embed

        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        monkeypatch.setattr(ingestion, "embedding_phase", phase)
        settings = Settings(
            _env_file=None,
            ioqs_page_size=2,
            embedding_batch_size=2,
            embedding_concurrency=2,
            openai_api_key=None,
        )
        job_id = await helpers.run_ingestion(sessions, settings=settings, mode=mode)
        assert not responses
        return await get_article_scan_result(sessions, job_id)

    return invoke


def test_mixed_batches_retry_and_history(database, vector_run):
    run, sessions = database
    calls = []
    active = peak = 0

    async def embed(texts):
        nonlocal active, peak
        calls.append(texts)
        number = len(calls)
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0.02 if number == 1 else 0)
        active -= 1
        if number == 2:
            raise TimeoutError()
        return [
            EmbeddingResult(
                i,
                [float(next(j for j in range(17, 23) if f"مقال {j}" in texts[i]))]
                * 3072,
            )
            for i in reversed(range(len(texts)))
        ]

    async def verify():
        empty = await vector_run(sessions, embed)
        assert not empty.local_items and not calls
        first = await vector_run(sessions, embed, IngestionMode.FULL, 6)
        assert peak == 2 and len(calls) == 3 and all(len(t) == 2 for t in calls)
        assert first.observed == 6 and not first.local_items
        assert len([i for i in first.items if i.failed]) == 2
        async with sessions() as session:
            assert len((await session.exec(select(ChunkEmbedding))).all()) == 4
        retry = await vector_run(sessions, embed)
        assert len(calls) == 4 and calls[-1] == calls[1]
        assert (
            not retry.inventory_complete
            and retry.observed == 0
            and len(retry.local_items) == 2
        )
        assert all(not i.failed and i.action is None for i in retry.local_items)
        await vector_run(sessions, embed)
        assert len(calls) == 4 and first == await get_article_scan_result(
            sessions, first.job_id
        )
        async with sessions() as session:
            rows = (
                await session.exec(
                    select(Article, DocumentGeneration, ChunkEmbedding)
                    .select_from(Article)
                    .join(
                        DocumentGeneration,
                        col(DocumentGeneration.source_id) == Article.id,
                    )
                    .join(
                        DocumentChunk,
                        col(DocumentChunk.generation_id) == DocumentGeneration.id,
                    )
                    .join(
                        ChunkEmbedding, col(ChunkEmbedding.chunk_id) == DocumentChunk.id
                    )
                )
            ).all()
            assert len(rows) == 6
            for article, generation, vector in rows:
                assert (
                    article.indexing_status == ArticleIndexingStatus.INDEXED
                    and article.active_generation_id == generation.id
                )
                assert generation.status == DocumentGenerationStatus.COMPLETE
                assert generation.completed_at is not None
                assert (
                    vector.embedding_model_id == generation.embedding_model_id
                    and vector.embedding[0] == article.upstream_id
                )

    run(verify())


def test_bad_responses_stale_source_and_systemic_error(database, vector_run):
    run, sessions = database
    good = EmbeddingResult(0, [1.0] * 3072)

    async def verify():
        await vector_run(sessions, None, IngestionMode.CHUNK_ONLY, 2)
        for response in (
            [good],
            [good, good],
            [good, EmbeddingResult(1, [0.0])],
            [good, EmbeddingResult(1, [float("nan")] * 3072)],
        ):

            async def invalid(texts):
                return response

            report = await vector_run(sessions, invalid)
            assert len(report.local_items) == 2 and all(
                i.failed for i in report.local_items
            )
            async with sessions() as session:
                items = (
                    await session.exec(
                        select(IngestionJobItem).where(
                            IngestionJobItem.job_id == report.job_id
                        )
                    )
                ).all()
                assert len(items) == 2 and all(
                    i.failed_phase == IngestionPhase.EMBED for i in items
                )
                assert not (await session.exec(select(ChunkEmbedding))).all()

        async def broken(texts):
            raise RuntimeError("provider unavailable")

        with pytest.raises(RuntimeError, match="provider unavailable"):
            await vector_run(sessions, broken)
        async with sessions() as session:
            job = (
                await session.exec(
                    select(IngestionJob).order_by(col(IngestionJob.id).desc())
                )
            ).first()
            assert (
                job.status == IngestionJobStatus.FAILED
                and job.phase == IngestionPhase.EMBED
            )

        async def stale(texts):
            async with sessions.begin() as session:
                article = (
                    await session.exec(select(Article).where(Article.upstream_id == 17))
                ).one()
                article.last_ingestion_time += timedelta(seconds=1)
            return [good, EmbeddingResult(1, [2.0] * 3072)]

        result = await vector_run(sessions, stale)
        assert [i.upstream_id for i in result.local_items if i.failed] == [17]
        async with sessions() as session:
            vector = (await session.exec(select(ChunkEmbedding))).one()
            chunk = await session.get(DocumentChunk, vector.chunk_id)
            assert (await session.get(Article, chunk.source_id)).upstream_id == 18

    run(verify())


def test_batch_write_rollback(database, vector_run, monkeypatch):
    run, sessions = database
    original = vector_storage.add_chunk_embedding
    writes = 0

    async def fail_second(*args, **kwargs):
        nonlocal writes
        await original(*args, **kwargs)
        writes += 1
        if writes == 2:
            raise RuntimeError("storage interrupted")

    async def embed(texts):
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify():
        monkeypatch.setattr(vector_storage, "add_chunk_embedding", fail_second)
        with pytest.raises(RuntimeError, match="storage interrupted"):
            await vector_run(sessions, embed, IngestionMode.FULL, 2)
        async with sessions() as session:
            assert not (await session.exec(select(ChunkEmbedding))).all()
        await vector_run(sessions, embed)
        assert writes == 4

        # A historical build without a pin must never reach the provider.
        async with sessions.begin() as session:
            for article in (await session.exec(select(Article))).all():
                article.active_generation_id = None
                article.indexing_status = ArticleIndexingStatus.CHUNKED
            for build in (await session.exec(select(DocumentGeneration))).all():
                build.status = DocumentGenerationStatus.BUILDING
                build.completed_at = None
            generation = (await session.exec(select(DocumentGeneration))).first()
            generation.embedding_model_id = None
            historical_id = generation.id
            for vector in (await session.exec(select(ChunkEmbedding))).all():
                await session.delete(vector)
        report = await vector_run(sessions, embed)
        assert writes == 5 and report.observed == 0
        assert len(report.local_items) == 2 and report.failed == 1
        assert report.failed_items[0].incompatible_generation_id == historical_id

    run(verify())


@pytest.mark.parametrize(
    "change",
    [
        "replace",
        "delete",
        "restore",
        "model",
        "content",
        "gap",
        "count",
        "vector",
        "missing",
        "owner",
        "resource",
        "phase",
    ],
)
def test_publication_rechecks_locked_state(database, vector_run, monkeypatch, change):
    run, sessions = database
    activate = embedding.activate_generation

    async def race(factory, job_id, configuration, work):
        # Another transaction commits between vector storage and publication.
        async with sessions.begin() as session:
            article = await session.get(Article, work.source_id)
            generation = await session.get(DocumentGeneration, work.generation_id)
            chunk = await session.get(DocumentChunk, work.chunk_id)
            vector = await session.get(
                ChunkEmbedding, (work.chunk_id, configuration.id)
            )
            assert vector is not None
            if change == "replace":
                article.updated_at += timedelta(seconds=1)
            elif change == "delete":
                article.deleted_at = article.last_ingestion_time
            elif change == "restore":
                article.last_ingestion_time += timedelta(seconds=1)
            elif change == "model":
                generation.embedding_model_id = None
            elif change == "content":
                chunk.content = "حق"
            elif change == "gap":
                chunk.chunk_index = 3
            elif change == "count":
                generation.expected_chunk_count += 1
            elif change == "vector":
                vector.embedding = [1.0]
            elif change == "missing":
                await session.delete(vector)
            elif change == "resource":
                chunk.source_type = SourceType.TAG
            elif change == "owner":
                chunk.source_id += 1
            else:
                job = await session.get(IngestionJob, job_id)
                job.status = IngestionJobStatus.FAILED
        await activate(factory, job_id, configuration, work)

    async def embed(texts):
        return [EmbeddingResult(0, [1.0] * 3072)]

    async def verify():
        monkeypatch.setattr(embedding, "activate_generation", race)
        await vector_run(sessions, None, IngestionMode.CHUNK_ONLY, 1)
        if change == "phase":
            with pytest.raises(RuntimeError, match="Inactive"):
                await vector_run(sessions, embed)
        else:
            report = await vector_run(sessions, embed)
            assert report.failed == 1
        async with sessions() as session:
            article = (await session.exec(select(Article))).one()
            generation = (await session.exec(select(DocumentGeneration))).one()
            assert (
                article.active_generation_id is None
                and article.indexing_status == ArticleIndexingStatus.CHUNKED
            )
            assert (
                generation.status == DocumentGenerationStatus.BUILDING
                and generation.completed_at is None
            )

    run(verify())


def test_activation_rollback_and_cached_retry(database, vector_run, monkeypatch):
    run, sessions = database
    update = generation_activation.set_processing_item_failure

    async def interrupt(session, **kwargs):
        await update(session, **kwargs)
        await session.flush()
        assert (
            await session.exec(select(Article))
        ).one().active_generation_id is not None
        raise RuntimeError("publication interrupted")

    async def embed(texts):
        return [EmbeddingResult(0, [1.0] * 3072)]

    async def verify():
        monkeypatch.setattr(
            generation_activation, "set_processing_item_failure", interrupt
        )
        with pytest.raises(RuntimeError, match="publication interrupted"):
            await vector_run(sessions, embed, IngestionMode.FULL, 1)
        async with sessions() as session:
            article = (await session.exec(select(Article))).one()
            generation = (await session.exec(select(DocumentGeneration))).one()
            assert (
                article.active_generation_id is None
                and article.indexing_status == ArticleIndexingStatus.CHUNKED
            )
            assert (
                generation.status == DocumentGenerationStatus.BUILDING
                and generation.completed_at is None
            )
            citation = (await session.exec(select(DocumentChunk))).one().model_dump()
            assert (
                await session.exec(select(ChunkEmbedding))
            ).one().chunk_id == citation["id"]
        monkeypatch.setattr(
            generation_activation, "set_processing_item_failure", update
        )
        activate = embedding.activate_generation

        async def retry(factory, job_id, configuration, work):
            async with sessions.begin() as session:
                await vector_storage.record_embedding_failure(session, job_id, work)
            await activate(factory, job_id, configuration, work)

        monkeypatch.setattr(embedding, "activate_generation", retry)
        report = await vector_run(sessions, None)
        assert len(report.local_items) == 1 and not report.failed
        async with sessions() as session:
            item = (
                await session.exec(
                    select(IngestionJobItem).where(
                        IngestionJobItem.job_id == report.job_id
                    )
                )
            ).one()
            assert item.failed_phase is None
            assert (
                await session.get(Article, article.id)
            ).active_generation_id == generation.id
            assert (
                await session.get(DocumentGeneration, generation.id)
            ).completed_at is not None
            assert (
                await session.exec(select(DocumentChunk))
            ).one().model_dump() == citation

    run(verify())


def test_multi_window_activation(database, vector_run):
    run, sessions = database
    calls = 0

    async def embed(texts):
        nonlocal calls
        calls += 1
        async with sessions() as session:
            assert (
                await session.exec(select(Article))
            ).one().active_generation_id is None
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify():
        records = [record(17, description="<p>كُتِبَ عَلَيْكُمُ الصِّيَامُ</p>" * 180)]
        report = await vector_run(sessions, embed, IngestionMode.FULL, records=records)
        assert calls > 2 and not report.failed
        async with sessions() as session:
            article = (await session.exec(select(Article))).one()
            generation = await session.get(
                DocumentGeneration, article.active_generation_id
            )
            assert generation.status == DocumentGenerationStatus.COMPLETE
            assert generation.expected_chunk_count == len(
                (await session.exec(select(ChunkEmbedding))).all()
            )

    run(verify())


def test_earlier_chunk_must_still_match_citation(database, vector_run, monkeypatch):
    run, sessions = database
    activate = embedding.activate_generation

    async def change_first(factory, job_id, configuration, work):
        async with sessions.begin() as session:
            first, last = (
                await session.exec(
                    select(DocumentChunk).order_by(col(DocumentChunk.chunk_index))
                )
            ).all()
            assert last.id == work.chunk_id and first.content == "نص"
            first.content = "حق"
            text = build_embedding_input(
                input_format_version="v1",
                article_title=work.context,
                section=None,
                content=first.content,
            )
            assert (
                count_tokens(text, encoding=configuration.encoding) == first.token_count
            )
        await activate(factory, job_id, configuration, work)

    async def embed(texts):
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify():
        monkeypatch.setattr(embedding, "activate_generation", change_first)
        records = [record(17, description="<p>نص</p><h2>الصيام</h2><p>تفسير</p>")]
        report = await vector_run(sessions, embed, IngestionMode.FULL, records=records)
        assert (
            report.failed == 1
            and report.failed_items[0].failed_phase == IngestionPhase.EMBED
        )
        async with sessions() as session:
            article = (await session.exec(select(Article))).one()
            assert (
                article.active_generation_id is None
                and article.indexing_status == ArticleIndexingStatus.CHUNKED
            )

    run(verify())


def test_saved_corpus_publication(database, vector_run):
    run, sessions = database
    path = Path(__file__).resolve().parents[4] / "docs/ioqs_articles_sample.json"
    records = json.loads(path.read_text(encoding="utf-8"))["articles"]
    submitted = 0

    async def embed(texts):
        nonlocal submitted
        submitted += len(texts)
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify():
        report = await vector_run(sessions, embed, IngestionMode.FULL, records=records)
        assert report.observed == 20 and report.failed == 0
        assert submitted == 370
        async with sessions() as session:
            rows = (
                await session.exec(
                    select(Article, DocumentGeneration).join(
                        DocumentGeneration,
                        col(Article.active_generation_id) == DocumentGeneration.id,
                    )
                )
            ).all()
            assert len(rows) == 20
            assert all(
                a.indexing_status == ArticleIndexingStatus.INDEXED
                and g.status == DocumentGenerationStatus.COMPLETE
                and g.embedding_model_id == report.embedding_model_id
                for a, g in rows
            )
            assert sum(g.persisted_chunk_count for _, g in rows) == submitted

    run(verify())


def test_rebuild_visibility_and_pre_deletion_replay(database, vector_run, monkeypatch):
    """Observe committed visibility independently of the writer's session."""

    run, sessions = database
    activate = embedding.activate_generation
    chunk = ingestion.chunk_articles
    previous: list[EmbeddingWork[str]] = []
    phase_checks = []
    attempts = []

    async def visible():
        # The retrieval endpoint is a later step. Query only published article vectors.
        async with sessions() as session:
            statement = (
                select(
                    DocumentGeneration.id,
                    DocumentChunk.content,
                    DocumentChunk.start_offset,
                    DocumentChunk.end_offset,
                )
                .select_from(Article)
                .join(
                    DocumentGeneration,
                    col(Article.active_generation_id) == DocumentGeneration.id,
                )
                .join(
                    DocumentChunk,
                    col(DocumentChunk.generation_id) == DocumentGeneration.id,
                )
                .join(ChunkEmbedding, col(ChunkEmbedding.chunk_id) == DocumentChunk.id)
                .where(
                    Article.upstream_id == 17,
                    col(Article.deleted_at).is_(None),
                    Article.indexing_status == ArticleIndexingStatus.INDEXED,
                    DocumentGeneration.status == DocumentGenerationStatus.COMPLETE,
                    col(DocumentGeneration.source_id) == Article.id,
                    DocumentChunk.source_id == Article.id,
                    ChunkEmbedding.embedding_model_id
                    == DocumentGeneration.embedding_model_id,
                )
                .order_by(col(DocumentChunk.chunk_index))
            )
            return (await session.exec(statement)).all()

    async def verify_retirement(factory, **kwargs):
        assert not await visible()
        async with sessions() as session:
            article = (await session.exec(select(Article))).one()
            assert article.indexing_status == ArticleIndexingStatus.CLEANED
            assert article.active_generation_id is None
            assert not (await session.exec(select(DocumentChunk))).all()
            assert not (await session.exec(select(ChunkEmbedding))).all()
            builds = (await session.exec(select(DocumentGeneration))).all()
            assert all(g.status == DocumentGenerationStatus.RETIRED for g in builds)
            phase_checks.append(len(builds))
        await chunk(factory, **kwargs)

    async def observe_activation(factory, job_id, configuration, work):
        assert not await visible()
        if previous:
            # The restored article retained its upstream timestamp. A late result
            # from the retired generation still cannot publish under this job.
            stale = previous[0]
            assert (
                stale.version == work.version and stale.ingested_at < work.ingested_at
            )
            assert stale.generation_id != work.generation_id
            await activate(factory, job_id, configuration, stale)
            assert not await visible()
            async with sessions() as session:
                old = await session.get(DocumentGeneration, stale.generation_id)
                assert old.status == DocumentGenerationStatus.RETIRED
                item = (
                    await session.exec(
                        select(IngestionJobItem).where(
                            IngestionJobItem.job_id == job_id
                        )
                    )
                ).one()
                assert item.failed and item.failed_phase == IngestionPhase.EMBED
        else:
            previous.append(work)
        await activate(factory, job_id, configuration, work)

    async def embed(texts):
        attempts.append(len(texts))
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def partial(texts):
        if len(texts) == 1:
            raise TimeoutError()
        return await embed(texts)

    async def verify():
        first = await vector_run(sessions, embed, IngestionMode.FULL, 1)
        original = (await visible())[0][0]
        async with sessions() as session:
            article = (await session.exec(select(Article))).one()
            version = article.last_ingestion_time + timedelta(seconds=1)
        sections = ["تمهيد", "تفسير", "خاتمة"]
        html = "".join(f"<h2>{s}</h2><p>نص</p>" for s in sections)
        revised = record(17, updated_at=version.isoformat(), description=html)
        monkeypatch.setattr(ingestion, "chunk_articles", verify_retirement)
        monkeypatch.setattr(embedding, "activate_generation", observe_activation)
        change = await vector_run(
            sessions, None, IngestionMode.CHUNK_ONLY, records=[revised]
        )
        assert change.updated == 1 and not await visible()
        failed = await vector_run(sessions, partial)
        assert failed.failed == 1 and not await visible()
        async with sessions() as session:
            assert len((await session.exec(select(ChunkEmbedding))).all()) == 2
            assert (
                await session.get(DocumentGeneration, original)
            ).status == DocumentGenerationStatus.RETIRED
        tombstone = dict(
            revised, deleted_at=(version + timedelta(seconds=1)).isoformat()
        )
        deleted = await vector_run(
            sessions, None, IngestionMode.SYNC_ONLY, records=[tombstone]
        )
        assert deleted.soft_deleted == 1 and not await visible()
        restored = await vector_run(
            sessions, None, IngestionMode.CHUNK_ONLY, records=[revised]
        )
        assert restored.restored == 1 and phase_checks == [1, 2] and not await visible()
        result = await vector_run(sessions, embed)
        assert (
            not result.failed and result.embedding_model_id == first.embedding_model_id
        )
        rows = await visible()
        assert len(rows) == 3 and len({row[0] for row in rows}) == 1
        assert rows[0][0] not in (original, previous[0].generation_id)
        readable = "\n\n".join(f"{s}\n\nنص" for s in sections)
        for (_, content, start, end), section in zip(rows, sections, strict=True):
            assert readable[start:end] == content == f"{section}\n\nنص"
        assert attempts[:2] == [1, 2] and sorted(attempts[2:]) == [1, 2]
        assert await get_article_scan_result(sessions, failed.job_id) == failed

    run(verify())


def test_storage_rechecks_vectors_written_during_dispatch(database, vector_run):
    run, sessions = database

    async def embed(texts):
        # Another writer finishes chunk 301 and leaves a short vector for 302.
        async with sessions.begin() as session:
            rows = (
                await session.exec(
                    select(DocumentChunk.id, DocumentGeneration.embedding_model_id)
                    .join(
                        DocumentGeneration,
                        col(DocumentGeneration.id) == DocumentChunk.generation_id,
                    )
                    .order_by(col(DocumentChunk.id))
                )
            ).all()
            for (chunk_id, model_id), size in zip(rows, (3072, 1), strict=True):
                assert chunk_id is not None and model_id is not None
                session.add(
                    ChunkEmbedding(
                        chunk_id=chunk_id,
                        embedding_model_id=model_id,
                        embedding=[2.0] * size,
                    )
                )
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify():
        report = await vector_run(sessions, embed, IngestionMode.FULL, 2)
        assert not report.failed
        async with sessions() as session:
            cached, repaired = (
                await session.exec(
                    select(ChunkEmbedding).order_by(col(ChunkEmbedding.chunk_id))
                )
            ).all()
            assert list(cached.embedding) == [2.0] * 3072
            assert list(repaired.embedding) == [1.0] * 3072

    run(verify())
