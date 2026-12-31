import asyncio

import httpx
import pytest
from sqlmodel import select

from src.articles.models.storage import (
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    SourceType,
)
from src.articles.services import preparation, scan_reports
from src.core.config.settings import Settings
from src.ingestion.services import ingestion
from src.embeddings.models.embeddings import ChunkEmbedding

from src.articles.repositories.articles import (
    get_article_by_upstream_id,
    get_article_inventory,
)
from src.articles.repositories.indexing import get_indexing_candidates
from src.ingestion.services.cleaning import CleanedHTML
from src.articles.services.preparation import (
    load_article_for_indexing,
    _persist_skipped_article,
)
from src.articles.schemas.ioqs import IOQSArticlePage
from src.ingestion.services.mirroring import mirror_page
from src.articles.services.synchronization import (
    article_scan_operations,
    start_article_scan,
)
from src.articles.tests.ingestion.ioqs import pages, record, scan
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.tests import helpers
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401


def test_preparation_rechecks_pending_milestone(database):
    run, sessions = database

    async def verify():
        records = [record(17), record(18)]
        report = await scan(sessions, *records)
        async with sessions.begin() as session:
            standalone = await session.get(IngestionJob, report.job_id)
            assert standalone.mode == IngestionMode.SYNC_ONLY
            assert standalone.phase == IngestionPhase.SYNCHRONIZE
            assert standalone.status == IngestionJobStatus.COMPLETED
            assert standalone.inventory_complete
            # Article 18 already finished preparation. Only 17 needs a retry.
            other = await get_article_by_upstream_id(session, 18)
            other.indexing_status = ArticleIndexingStatus.CLEANED

        # Build the PREPARE handoff separately so the standalone report stays intact.
        job_id = await start_article_scan(sessions, 2)
        async with sessions() as session:
            inventory = await get_article_inventory(session)
        await mirror_page(
            sessions,
            operations=article_scan_operations(),
            job_id=job_id,
            page=IOQSArticlePage.model_validate(pages(records)[0]),
            inventory=inventory,
        )
        async with sessions.begin() as session:
            job = await session.get(IngestionJob, job_id)
            job.mode = IngestionMode.PREPARE_ONLY
            job.phase = IngestionPhase.PREPARE
            job.inventory_complete = True
        async with sessions() as session:
            (candidate,) = await get_indexing_candidates(
                session, job_id=job_id, after_article_id=None, limit=10
            )
            assert candidate.upstream_id == 17
        assert await load_article_for_indexing(sessions, candidate) is not None

        # Simulate a concurrent milestone change without changing the snapshot.
        for status in ArticleIndexingStatus:
            if status == ArticleIndexingStatus.PENDING:
                continue
            async with sessions.begin() as session:
                article = await get_article_by_upstream_id(session, 17)
                article.indexing_status = status
            assert await load_article_for_indexing(sessions, candidate) is None
            async with sessions() as session:
                assert not await get_indexing_candidates(
                    session, job_id=job_id, after_article_id=None, limit=10
                )
            assert not await _persist_skipped_article(
                sessions,
                job_id=job_id,
                candidate=candidate,
                cleaned=CleanedHTML(html="<p>...</p>", indexable=False),
            )
            async with sessions() as session:
                saved = await get_article_by_upstream_id(session, 17)
                assert saved.indexing_status == status
                assert saved.cleaned_html is None

        # A late PREPARE result cannot clear a failure after the job advances.
        key = (job_id, SourceType.ARTICLE, 17)
        async with sessions.begin() as session:
            article = await get_article_by_upstream_id(session, 17)
            article.indexing_status = ArticleIndexingStatus.PENDING
            item = await session.get(IngestionJobItem, key)
            item.failed, item.failed_phase = True, IngestionPhase.PREPARE
            job = await session.get(IngestionJob, job_id)
            job.mode, job.phase = IngestionMode.FULL, IngestionPhase.CHUNK
        cleaned = CleanedHTML(html="<p>...</p>", indexable=False)

        async def retry():
            return await _persist_skipped_article(
                sessions, job_id=job_id, candidate=candidate, cleaned=cleaned
            )

        with pytest.raises(RuntimeError, match="eligible for preparation"):
            await retry()
        async with sessions.begin() as session:
            item = await session.get(IngestionJobItem, key)
            assert item.failed and item.failed_phase == IngestionPhase.PREPARE
            job = await session.get(IngestionJob, job_id)
            job.phase = IngestionPhase.PREPARE
        assert await retry()
        async with sessions() as session:
            item = await session.get(IngestionJobItem, key)
            assert not item.failed and item.failed_phase is None
            article = await get_article_by_upstream_id(session, 17)
            assert article.indexing_status == ArticleIndexingStatus.SKIPPED
            assert article.cleaned_html == cleaned.html

    run(verify())


@pytest.fixture
def prepare_run(monkeypatch):
    settings = Settings(
        _env_file=None, ioqs_page_size=2, indexing_batch_size=1, openai_api_key=None
    )

    async def forbidden(*args, **kwargs):
        pytest.fail("Preparation reached a later phase")

    monkeypatch.setattr(ingestion, "chunk_articles", forbidden)
    monkeypatch.setattr(ingestion, "embed_articles", forbidden)

    async def invoke(sessions, records):
        responses = pages(records)

        async def send(self, request, **kwargs):
            assert request.url.host == "ioqs.org"
            return httpx.Response(200, json=responses.pop(0), request=request)

        monkeypatch.setattr(httpx.AsyncClient, "send", send)
        job_id = await helpers.run_ingestion(
            sessions, settings=settings, mode=IngestionMode.PREPARE_ONLY
        )
        assert not responses
        async with sessions() as session:
            job = await session.get(IngestionJob, job_id)
            assert job.phase == IngestionPhase.PREPARE and job.inventory_complete
            assert job.status == IngestionJobStatus.COMPLETED and job.finished_at
            for model in (DocumentGeneration, DocumentChunk, ChunkEmbedding):
                assert not (await session.exec(select(model))).all()
        return job_id

    return invoke


def test_prepare_only_batches_and_retry(database, prepare_run, monkeypatch):
    run, sessions = database
    html = '<p class="MsoNormal" dir="rtl"><span>كُتِبَ</span><span> عَلَيْكُمُ</span><o:p></o:p></p><script>bad()</script><p>الصِّيَامُ</p>'
    records = [
        record(17, description=html),
        record(18, description="<p>...</p>"),
        record(19),
    ]
    clean = preparation.clean_article_html
    seen = []

    def reject_once(description):
        seen.append(description)
        if len(seen) == 1:
            raise ValueError("bad content")
        return clean(description)

    monkeypatch.setattr(preparation, "clean_article_html", reject_once)

    async def verify():
        first = await prepare_run(sessions, records)
        assert seen == [r["description"] for r in records]
        async with sessions() as session:
            a, b, c = [
                await get_article_by_upstream_id(session, i) for i in (17, 18, 19)
            ]
            assert (
                a.indexing_status == ArticleIndexingStatus.PENDING
                and a.cleaned_html is None
            )
            assert (
                b.indexing_status == ArticleIndexingStatus.SKIPPED
                and b.cleaned_html == "<p>...</p>"
            )
            assert (
                c.indexing_status == ArticleIndexingStatus.CLEANED
                and c.cleaned_html == "<p>نص</p>"
            )
            item = await session.get(IngestionJobItem, (first, SourceType.ARTICLE, 17))
            assert item.failed and item.failed_phase == IngestionPhase.PREPARE
        history = await scan_reports.get_article_scan_result(sessions, first)
        assert history.failed == 1 and history.inserted == 3
        second = await prepare_run(sessions, records)
        report = await scan_reports.get_article_scan_result(sessions, second)
        assert report.unchanged == 3 and report.failed == 0
        async with sessions() as session:
            a = await get_article_by_upstream_id(session, 17)
            assert (
                a.description == html
                and a.indexing_status == ArticleIndexingStatus.CLEANED
            )
            assert a.cleaned_html == '<p dir="rtl">كُتِبَ عَلَيْكُمُ</p><p>الصِّيَامُ</p>'
        await prepare_run(sessions, records)
        assert seen[3:] == [html]  # Third pass has no eligible articles.
        assert await scan_reports.get_article_scan_result(sessions, first) == history

    run(verify())


@pytest.mark.parametrize(
    "point",
    [
        "mode",
        "skip_mode",
        "inventory",
        "snapshot",
        "stale_failure",
        "deleted",
        "rollback",
        "cancel",
    ],
)
def test_preparation_write_guards(database, prepare_run, monkeypatch, point):
    run, sessions = database
    persist = preparation._persist_preparation
    update = preparation.set_processing_item_failure

    async def intercept(factory, *, job_id, candidate, cleaned):
        async with sessions.begin() as session:
            job = await session.get(IngestionJob, job_id)
            article = await get_article_by_upstream_id(session, 17)
            if point in ("mode", "skip_mode"):
                job.mode = IngestionMode.SYNC_ONLY
            elif point == "inventory":
                job.inventory_complete = False
            elif point in ("snapshot", "stale_failure"):
                article.name = "عنوان جديد"
            elif point == "deleted":
                article.deleted_at = article.last_ingestion_time
        try:
            return await persist(
                factory, job_id=job_id, candidate=candidate, cleaned=cleaned
            )
        finally:
            if point in ("mode", "skip_mode", "inventory"):
                async with sessions.begin() as session:
                    job = await session.get(IngestionJob, job_id)
                    job.mode = IngestionMode.PREPARE_ONLY
                    job.inventory_complete = True

    async def interrupt(session, **kwargs):
        await update(session, **kwargs)
        await session.flush()
        if point == "cancel":
            raise asyncio.CancelledError
        raise RuntimeError("storage failed")

    monkeypatch.setattr(preparation, "_persist_preparation", intercept)
    if point in ("rollback", "cancel"):
        monkeypatch.setattr(preparation, "set_processing_item_failure", interrupt)

    if point == "stale_failure":

        def reject(description):
            raise ValueError("malformed content")

        monkeypatch.setattr(preparation, "clean_article_html", reject)

    async def verify():
        records = [
            record(17, description="..." if point == "skip_mode" else "<p>نص</p>")
        ]
        stale = point in ("snapshot", "stale_failure", "deleted")
        if stale:
            await prepare_run(sessions, records)
        else:
            with pytest.raises(
                asyncio.CancelledError if point == "cancel" else RuntimeError
            ):
                await prepare_run(sessions, records)
        async with sessions() as session:
            job = (await session.exec(select(IngestionJob))).one()
            assert job.status == (
                IngestionJobStatus.COMPLETED if stale else IngestionJobStatus.FAILED
            )
            a = await get_article_by_upstream_id(session, 17)
            assert (
                a.indexing_status == ArticleIndexingStatus.PENDING
                and a.cleaned_html is None
            )
            item = await session.get(IngestionJobItem, (job.id, SourceType.ARTICLE, 17))
            assert not item.failed and item.failed_phase is None

    run(verify())
