import httpx
import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlmodel import col, select

from src.articles.clients.ioqs import IOQSPaginationError, IOQSRequestError
from src.articles.models.storage import SourceType
from src.articles.repositories.storage import get_article_by_upstream_id
from src.articles.schemas.ioqs import IOQSArticlePage
from src.articles.services.lifecycle import MirrorAction
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    get_article_scan_result,
    mirror_page,
    scan_articles,
    start_article_scan,
)
from src.articles.tests.ingestion.ioqs import client_for, pages, record, scan
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionJobStatus
from src.ingestion.repositories.jobs import set_job_item_failure
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401


async def latest(sessions):
    async with sessions() as session:
        return (
            await session.exec(
                select(IngestionJob).order_by(col(IngestionJob.id).desc())
            )
        ).first()


def test_running_checkpoint_replay_and_exclusion(database):
    run, sessions = database

    async def verify():
        await scan(sessions, record(1))
        job_id = await start_article_scan(sessions, 2)
        running = await latest(sessions)
        assert running.status == IngestionJobStatus.RUNNING
        assert running.id == job_id and running.attempts == 1
        assert running.created_at <= running.started_at and running.finished_at is None
        assert running.next_page == 1 and running.expected_total is None
        with pytest.raises(RuntimeError, match="running"):
            await scan(sessions)
        page = IOQSArticlePage.model_validate(
            pages([record(2), record(3), record(4)])[0]
        )
        await mirror_page(sessions, job_id=job_id, page=page, inventory={})
        saved = await get_article_scan_result(sessions, job_id)
        assert saved.pages == 1 and saved.inserted == 2 and not saved.inventory_complete
        assert not saved.missing
        progress = await latest(sessions)
        assert (progress.next_page, progress.page_size, progress.expected_total) == (
            2,
            2,
            3,
        )
        await mirror_page(sessions, job_id=job_id, page=page, inventory={})
        async with client_for([]) as client:
            assert await scan_articles(sessions, client, job_id=job_id) == saved
        assert (await latest(sessions)).id == job_id

    run(verify())


def test_failed_page_is_atomic_and_preserves_checkpoint(database):
    run, sessions = database

    async def verify():
        await scan(sessions, record(9))
        # seq is a PostgreSQL integer. Force an actual INSERT failure after item 3 flushes.
        with pytest.raises(DBAPIError):
            await scan(sessions, record(1), record(2), record(3), record(4, seq=2**40))
        job = await latest(sessions)
        assert job.status == IngestionJobStatus.FAILED
        assert job.created_at <= job.started_at <= job.finished_at
        assert job.next_page == 2 and job.expected_total == 4
        result = await get_article_scan_result(sessions, job.id)
        assert not result.inventory_complete and not result.missing
        assert result.pages == 1 and result.observed == 3 and result.inserted == 2
        assert result.failed == 1
        (failed,) = result.failed_items
        assert failed.upstream_id == 4 and failed.title == record(4)["name"]
        assert failed.action is failed.article_id is None
        async with sessions() as session:
            for identity in (1, 2, 3, 4):
                article = await get_article_by_upstream_id(session, identity)
                assert (article is not None) == (identity <= 2)
        replay = await scan(sessions, record(1), record(2), record(3), record(4))
        assert replay.unchanged == replay.inserted == 2
        assert await get_article_scan_result(sessions, job.id) == result

    run(verify())


def test_timeout_preserves_unseen_articles(database):
    run, sessions = database

    async def verify():
        await scan(sessions, record(1), record(9))
        first = pages([record(1), record(2), record(3)])[0]
        async with client_for([first, httpx.ReadTimeout("timeout")]) as client:
            with pytest.raises(IOQSRequestError):
                await scan_articles(sessions, client)
        job = await latest(sessions)
        partial = await get_article_scan_result(sessions, job.id)
        assert (
            partial.status == IngestionJobStatus.FAILED
            and not partial.inventory_complete
        )
        assert partial.unchanged == partial.inserted == partial.pages == 1
        assert not partial.failed and not partial.missing
        async with sessions() as session:
            assert await get_article_by_upstream_id(session, 9) is not None

    run(verify())


@pytest.mark.parametrize("bypass_validation", [False, True])
def test_empty_inventory_fails_without_deletion(database, bypass_validation):
    run, sessions = database

    async def verify():
        first = await scan(sessions, record(1))
        async with client_for(pages([])) as client:
            if bypass_validation:
                client.validate_page = lambda *_: None
            error = RuntimeError if bypass_validation else IOQSPaginationError
            with pytest.raises(error, match="(?i)empty"):
                await scan_articles(sessions, client)
        job = await latest(sessions)
        result = await get_article_scan_result(sessions, job.id)
        assert result.status == IngestionJobStatus.FAILED
        assert not result.inventory_complete and not result.missing
        assert result.observed == 0
        assert result.pages == int(bypass_validation)
        async with sessions() as session:
            article = await get_article_by_upstream_id(session, 1)
            assert article.id == first.items[0].article_id
        assert (await scan(sessions, record(1))).unchanged == 1

    run(verify())


def test_nonempty_inventory_deletes_once_and_reappearance_inserts(database):
    run, sessions = database

    async def verify():
        first = await scan(sessions, record(1), record(2))
        missing = await scan(sessions, record(3))
        assert missing.inventory_complete and missing.observed == 1
        assert [item.upstream_id for item in missing.missing] == [1, 2]
        async with sessions() as session:
            for identity in (1, 2):
                assert await get_article_by_upstream_id(session, identity) is None
        assert not (await scan(sessions, record(3))).missing
        new = await scan(sessions, record(1), record(3))
        assert new.inserted == 1 and new.items[0].article_id != first.items[0].article_id
        async with client_for([]) as client:
            assert await scan_articles(sessions, client, job_id=missing.job_id) == missing
        async with sessions() as session:
            assert await get_article_by_upstream_id(session, 1) is not None

    run(verify())


def test_snapshot_conflict_rolls_back_all_deletions(database):
    run, sessions = database

    async def verify():
        await scan(sessions, record(1), record(2))
        async with client_for(pages([record(3)])) as client:
            original = client.iter_pages

            async def edit_after_last_page():
                async for page in original():
                    yield page
                async with sessions.begin() as session:
                    article = await get_article_by_upstream_id(session, 2)
                    article.name = "edited"

            client.iter_pages = edit_after_last_page
            with pytest.raises(ArticleSnapshotConflict):
                await scan_articles(sessions, client)
        job = await latest(sessions)
        result = await get_article_scan_result(sessions, job.id)
        assert result.status == IngestionJobStatus.FAILED
        assert not result.inventory_complete and not result.missing
        assert result.inserted == 1
        async with sessions() as session:
            assert await get_article_by_upstream_id(session, 1) is not None
            assert (await get_article_by_upstream_id(session, 2)).name == "edited"
            assert await get_article_by_upstream_id(session, 3) is not None

    run(verify())


def test_resource_scoped_identity_failure_and_history(database):
    run, sessions = database

    async def verify():
        result = await scan(sessions, record(1))
        job = await latest(sessions)
        assert job.status == IngestionJobStatus.COMPLETED and job.inventory_complete
        assert (
            job.started_at <= job.finished_at and job.source_type == SourceType.ARTICLE
        )
        key = dict(job_id=result.job_id, upstream_id=1)
        tag = dict(
            **key,
            source_type=SourceType.TAG,
            source_id=91,
            title="tag",
            action=MirrorAction.UPDATE
        )
        async with sessions.begin() as session:
            session.add(IngestionJobItem(**tag))
            await session.flush()
            with pytest.raises(IntegrityError):
                async with session.begin_nested():
                    session.add(IngestionJobItem(**tag))
                    await session.flush()
            with pytest.raises(IntegrityError, match="ck_ingestion_job_items_outcome"):
                async with session.begin_nested():
                    session.add(
                        IngestionJobItem(
                            **key,
                            source_type=SourceType.VERSE_EXPLANATION,
                            title="invalid"
                        )
                    )
                    await session.flush()
            await set_job_item_failure(
                session, **key, source_type=SourceType.TAG, failed=True
            )
        assert await get_article_scan_result(sessions, job.id) == result
        async with sessions.begin() as session:
            await set_job_item_failure(
                session, **key, source_type=SourceType.ARTICLE, failed=True
            )
        failed = await get_article_scan_result(sessions, job.id)
        assert failed.inserted == failed.failed == failed.observed == 1
        assert failed.failed_items == failed.by_action()[MirrorAction.INSERT]
        async with sessions.begin() as session:
            await set_job_item_failure(
                session, **key, source_type=SourceType.ARTICLE, failed=False
            )
            assert (
                await session.get(IngestionJobItem, (job.id, SourceType.TAG, 1))
            ).failed
        assert await get_article_scan_result(sessions, job.id) == result
        missing = await scan(sessions, record(3))
        assert missing.missing_count == 1
        async with sessions() as session:
            assert await session.get(IngestionJobItem, (job.id, SourceType.TAG, 1))
            assert await get_article_by_upstream_id(session, 1) is None
        assert await get_article_scan_result(sessions, job.id) == result

    run(verify())
