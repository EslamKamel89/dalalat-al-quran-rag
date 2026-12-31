import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlmodel import col, select

from src.articles.clients.ioqs import IOQSPaginationError, IOQSRequestError
from src.articles.models.storage import SourceType
from src.articles.repositories.articles import (
    get_article_by_upstream_id,
    get_article_inventory,
)
from src.articles.schemas.ioqs import IOQSArticlePage
from src.articles.services.lifecycle import MirrorAction
from src.articles.services.mirroring import ArticleSnapshotConflict
from src.ingestion.services.mirroring import mirror_page
from src.ingestion.services.reconciliation import (
    complete_synchronization,
    fail_synchronization,
)
from src.articles.services.scan_reports import get_article_scan_result
from src.articles.services.synchronization import (
    article_scan_operations,
    scan_articles,
    start_article_scan,
    synchronize_articles,
)
from src.articles.tests.ingestion.ioqs import client_for, pages, record, scan
from src.core.persistence.database import create_database_engine, create_session_factory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.job_items import set_processing_item_failure
from src.ingestion.repositories.jobs import IngestionBusyError
from src.ingestion.services.delivery import (
    record_dispatch_outcome,
    reserve_job_recovery,
)
from src.ingestion.services.dispatch import ArticleDispatchError
from src.ingestion.services.ingestion import resolve_phases
from src.ingestion.services.job_lifecycle import (
    fail_ingestion_job,
    finish_processing_phase,
)
from src.ingestion.services.jobs import claim_delivery, start_ingestion_job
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


@pytest.mark.parametrize("mode", list(IngestionMode))
@pytest.mark.parametrize("queue_only", [False, True])
def test_job_start_by_mode(database, mode, queue_only):
    run, sessions = database

    async def verify():
        initial = resolve_phases(mode)[0]
        assert initial == (
            IngestionPhase.EMBED
            if mode == IngestionMode.EMBED_ONLY
            else IngestionPhase.SYNCHRONIZE
        )
        for phase in IngestionPhase:
            if phase != initial:
                with pytest.raises(ValueError, match="Initial ingestion phase"):
                    await start_ingestion_job(
                        sessions,
                        mode=mode,
                        initial_phase=phase,
                        page_size=13,
                        queue_only=queue_only,
                    )
        assert await latest(sessions) is None
        job_id = await start_ingestion_job(
            sessions,
            mode=mode,
            initial_phase=initial,
            page_size=13,
            queue_only=queue_only,
        )
        async with sessions() as session:
            job = await session.get(IngestionJob, job_id)
            assert job.source_type == SourceType.ARTICLE
            assert (job.mode, job.phase) == (mode, initial)
            # A fresh session sees job 42 before a worker begins attempt 1.
            assert job.created_at is not None and job.finished_at is None
            assert job.last_dispatch_outcome is None
            assert job.recovery_attempts == 0 and job.last_recovery_at is None
            if queue_only:
                assert job.dispatch_attempts == 1 and job.last_dispatch_at is not None
                assert job.status == IngestionJobStatus.QUEUED
                assert job.attempts == 0 and job.started_at is None
            else:
                assert job.dispatch_attempts == 0 and job.last_dispatch_at is None
                assert job.status == IngestionJobStatus.RUNNING
                assert job.attempts == 1 and job.created_at <= job.started_at
            assert job.next_page == 1 and job.page_size == 13
            assert job.expected_total is None and not job.inventory_complete
            assert not (await session.exec(select(IngestionJobItem))).all()

    run(verify())


@pytest.mark.parametrize("source", list(SourceType))
def test_queued_job_admission(database, source):
    run, sessions = database

    async def verify():
        # A committed QUEUED article blocks a new scan before its first attempt.
        # A queued tag or verse explanation leaves article admission available.
        async with sessions.begin() as session:
            session.add(
                IngestionJob(
                    source_type=source,
                    mode=IngestionMode.SYNC_ONLY,
                    phase=IngestionPhase.SYNCHRONIZE,
                    status=IngestionJobStatus.QUEUED,
                    page_size=10,
                    created_at=datetime.now(UTC),
                )
            )
        if source == SourceType.ARTICLE:
            with pytest.raises(IngestionBusyError):
                await start_article_scan(sessions, 10)
        else:
            await start_article_scan(sessions, 10)

        async with sessions() as session:
            jobs = (await session.exec(select(IngestionJob))).all()
            assert len(jobs) == (1 if source == SourceType.ARTICLE else 2)
            (queued,) = [job for job in jobs if job.source_type == source]
            assert queued.status == IngestionJobStatus.QUEUED
            assert queued.attempts == 0 and queued.started_at is None

    run(verify())


def test_competing_job_starts(database):
    run, sessions = database

    async def verify():
        results = await asyncio.gather(
            start_article_scan(sessions, 10),
            start_ingestion_job(
                sessions,
                mode=IngestionMode.EMBED_ONLY,
                initial_phase=IngestionPhase.EMBED,
                page_size=10,
            ),
            return_exceptions=True,
        )
        (error,) = [r for r in results if isinstance(r, RuntimeError)]
        assert isinstance(error, IngestionBusyError)
        async with sessions() as session:
            (job,) = (await session.exec(select(IngestionJob))).all()
            assert job.id in results and job.status == IngestionJobStatus.RUNNING

    run(verify())


@pytest.mark.parametrize("mode", list(IngestionMode))
def test_synchronization_handoff(database, mode):
    run, sessions = database

    async def verify():
        await scan(sessions, record(9))
        job_id = await start_ingestion_job(
            sessions, mode=mode, initial_phase=resolve_phases(mode)[0], page_size=2
        )
        initial = await latest(sessions)
        async with sessions() as session:
            inventory = await get_article_inventory(session)
        page = IOQSArticlePage.model_validate(pages([record(17)])[0])

        async def write(number):
            await mirror_page(
                sessions,
                operations=article_scan_operations(),
                job_id=job_id,
                inventory=inventory,
                page=page.model_copy(update={"current_page": number}),
            )

        local = mode == IngestionMode.EMBED_ONLY
        if not local:
            # Article 9 disappears. Its deletion and the phase change commit together.
            await write(1)
            await complete_synchronization(
                sessions, job_id, inventory, article_scan_operations()
            )
            await write(1)
        with pytest.raises(ValueError, match="inactive scan"):
            await write(1 if local else 2)
        with pytest.raises(RuntimeError, match="No active scan"):
            await complete_synchronization(
                sessions, job_id, inventory, article_scan_operations()
            )
        await fail_synchronization(sessions, job_id, None, SourceType.ARTICLE)

        job = await latest(sessions)
        assert job.id == job_id and job.mode == mode
        assert job.started_at == initial.started_at and job.attempts == 1
        assert job.inventory_complete == (not local)
        if mode == IngestionMode.SYNC_ONLY:
            assert job.status == IngestionJobStatus.COMPLETED and job.finished_at
            assert job.phase == IngestionPhase.SYNCHRONIZE
        else:
            assert job.status == IngestionJobStatus.RUNNING and job.finished_at is None
            assert job.phase == (
                IngestionPhase.EMBED if local else IngestionPhase.PREPARE
            )
        report = await get_article_scan_result(sessions, job_id)
        assert report.missing_count == report.observed == (0 if local else 1)
        async with sessions() as session:
            assert (await get_article_by_upstream_id(session, 9) is not None) == local
            assert (await get_article_by_upstream_id(session, 17) is None) == local

    run(verify())


@pytest.mark.parametrize("mode", list(IngestionMode))
def test_existing_job_synchronization(database, mode):
    run, sessions = database

    async def verify():
        job_id = await start_ingestion_job(
            sessions, mode=mode, initial_phase=resolve_phases(mode)[0], page_size=2
        )
        before = await get_article_scan_result(sessions, job_id)
        if mode != IngestionMode.EMBED_ONLY:
            async with client_for([], size=3) as client:
                with pytest.raises(ValueError, match="page size"):
                    await synchronize_articles(sessions, client, job_id=job_id)
            assert await get_article_scan_result(sessions, job_id) == before
            async with client_for(pages([record(1), record(2), record(3)])) as client:
                result = await synchronize_articles(sessions, client, job_id=job_id)
            assert result.job_id == job_id and result.inventory_complete
            assert result.pages == 2 and result.inserted == 3
        else:
            result = before

        # No responses are available. Replays and ineligible starts must stay local.
        async with client_for([]) as client:
            with pytest.raises(RuntimeError, match="not eligible"):
                await synchronize_articles(sessions, client, job_id=job_id)
            assert await scan_articles(sessions, client, job_id=job_id) == result
        async with sessions() as session:
            (job,) = (await session.exec(select(IngestionJob))).all()
            assert job.id == job_id and job.mode == mode
            if mode == IngestionMode.SYNC_ONLY:
                assert job.status == IngestionJobStatus.COMPLETED
            else:
                assert job.status == IngestionJobStatus.RUNNING
                assert job.phase == (
                    IngestionPhase.EMBED
                    if mode == IngestionMode.EMBED_ONLY
                    else IngestionPhase.PREPARE
                )

    run(verify())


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
        with pytest.raises(IngestionBusyError):
            await scan(sessions)
        page = IOQSArticlePage.model_validate(
            pages([record(2), record(3), record(4)])[0]
        )
        await mirror_page(
            sessions,
            operations=article_scan_operations(),
            job_id=job_id,
            page=page,
            inventory={},
        )
        saved = await get_article_scan_result(sessions, job_id)
        assert saved.pages == 1 and saved.inserted == 2 and not saved.inventory_complete
        assert not saved.missing
        progress = await latest(sessions)
        assert (progress.next_page, progress.page_size, progress.expected_total) == (
            2,
            2,
            3,
        )
        await mirror_page(
            sessions,
            operations=article_scan_operations(),
            job_id=job_id,
            page=page,
            inventory={},
        )
        async with client_for([]) as client:
            with pytest.raises(RuntimeError, match="already started"):
                await synchronize_articles(sessions, client, job_id=job_id)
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
            item = await session.get(IngestionJobItem, (job.id, SourceType.ARTICLE, 4))
            assert item.failed_phase == IngestionPhase.SYNCHRONIZE
            assert not item.local_only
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
        assert (
            new.inserted == 1 and new.items[0].article_id != first.items[0].article_id
        )
        async with client_for([]) as client:
            assert (
                await scan_articles(sessions, client, job_id=missing.job_id) == missing
            )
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
        article_id = result.items[0].article_id
        assert article_id is not None
        key = dict(job_id=result.job_id, upstream_id=1)
        tag = dict(
            **key,
            source_type=SourceType.TAG,
            source_id=91,
            title="tag",
            action=MirrorAction.UPDATE,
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
                            title="invalid",
                        )
                    )
                    await session.flush()
            await set_processing_item_failure(
                session,
                **key,
                source_type=SourceType.TAG,
                phase=IngestionPhase.PREPARE,
                failed=True,
                expected_source_id=tag["source_id"],
            )
        assert await get_article_scan_result(sessions, job.id) == result
        async with sessions.begin() as session:
            await set_processing_item_failure(
                session,
                **key,
                source_type=SourceType.ARTICLE,
                phase=IngestionPhase.PREPARE,
                failed=True,
                expected_source_id=article_id,
            )
        failed = await get_article_scan_result(sessions, job.id)
        assert failed.inserted == failed.failed == failed.observed == 1
        assert failed.failed_items == failed.by_action()[MirrorAction.INSERT]
        async with sessions.begin() as session:
            with pytest.raises(ValueError, match="phase mismatch"):
                await set_processing_item_failure(
                    session,
                    **key,
                    source_type=SourceType.ARTICLE,
                    phase=IngestionPhase.CHUNK,
                    failed=False,
                    expected_source_id=article_id,
                )
        # A replacement article with the same upstream ID cannot clear this failure.
        async with sessions.begin() as session:
            with pytest.raises(ValueError, match="source identity mismatch"):
                await set_processing_item_failure(
                    session,
                    **key,
                    source_type=SourceType.ARTICLE,
                    phase=IngestionPhase.PREPARE,
                    failed=False,
                    expected_source_id=article_id + 1,
                )
        async with sessions() as session:
            saved = await session.get(IngestionJobItem, (job.id, SourceType.ARTICLE, 1))
            assert saved.source_id == article_id
            assert saved.failed and saved.failed_phase == IngestionPhase.PREPARE
        async with sessions.begin() as session:
            await set_processing_item_failure(
                session,
                **key,
                source_type=SourceType.ARTICLE,
                phase=IngestionPhase.PREPARE,
                failed=False,
                expected_source_id=article_id,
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


def test_local_embedding_failure_and_retry(database):
    run, sessions = database

    async def verify():
        original = await scan(sessions, record(817))
        source_id = original.items[0].article_id
        assert source_id is not None
        prior = await latest(sessions)
        async with sessions.begin() as session:
            job = IngestionJob(
                source_type=SourceType.ARTICLE,
                mode=IngestionMode.EMBED_ONLY,
                phase=IngestionPhase.EMBED,
                status=IngestionJobStatus.RUNNING,
                created_at=prior.finished_at,
                page_size=prior.page_size,
            )
            session.add(job)
            await session.flush()
            key = dict(job_id=job.id, source_type=SourceType.ARTICLE, upstream_id=817)
            session.add(
                IngestionJobItem(
                    **key,
                    title=original.items[0].title,
                    source_id=source_id,
                    local_only=True,
                )
            )

        async def update(phase, failed, identity=source_id):
            async with sessions.begin() as session:
                await set_processing_item_failure(
                    session,
                    **key,
                    phase=phase,
                    failed=failed,
                    expected_source_id=identity,
                )

        async def check(failed):
            async with sessions() as session:
                item = await session.get(IngestionJobItem, key)
                assert item.failed is failed
                assert item.failed_phase == (IngestionPhase.EMBED if failed else None)
                assert item.local_only and not item.is_missing and item.action is None
                assert item.source_id == source_id
                assert not (await session.get(IngestionJob, job.id)).inventory_complete
                previous = await session.get(
                    IngestionJobItem, (original.job_id, SourceType.ARTICLE, 817)
                )
                assert previous.action == MirrorAction.INSERT
                assert not previous.failed and previous.failed_phase is None

        await check(False)
        await update(IngestionPhase.EMBED, True)
        for phase in (
            IngestionPhase.PREPARE,
            IngestionPhase.CHUNK,
            IngestionPhase.SYNCHRONIZE,
        ):
            with pytest.raises(ValueError):
                await update(phase, False)
        with pytest.raises(ValueError, match="identity mismatch"):
            await update(IngestionPhase.EMBED, False, source_id + 1)
        await check(True)
        await update(IngestionPhase.EMBED, False)
        await check(False)
        assert await get_article_scan_result(sessions, original.job_id) == original

    run(verify())


@pytest.mark.parametrize("mode", list(IngestionMode))
def test_processing_transitions(database, mode):
    run, sessions = database

    async def verify():
        phase = IngestionPhase
        passes = {
            IngestionMode.SYNC_ONLY: (),
            IngestionMode.PREPARE_ONLY: (phase.PREPARE,),
            IngestionMode.CHUNK_ONLY: (phase.PREPARE, phase.CHUNK),
            IngestionMode.FULL: (phase.PREPARE, phase.CHUNK, phase.EMBED),
            IngestionMode.EMBED_ONLY: (phase.EMBED,),
        }[mode]
        local = mode == IngestionMode.EMBED_ONLY
        job_id = await start_ingestion_job(
            sessions, mode=mode, initial_phase=resolve_phases(mode)[0], page_size=2
        )

        async def finish(expected):
            await finish_processing_phase(sessions, job_id=job_id, phase=expected)

        with pytest.raises(ValueError, match="inventory finalization"):
            await finish(phase.SYNCHRONIZE)
        if not local:
            async with client_for(pages([record(17)])) as client:
                await synchronize_articles(sessions, client, job_id=job_id)
        before = await latest(sessions)
        report = await get_article_scan_result(sessions, job_id)
        for expected in passes:
            job = await latest(sessions)
            assert job.phase == expected and job.status == IngestionJobStatus.RUNNING
            assert job.finished_at is None
            for wrong in set(phase) - {expected, phase.SYNCHRONIZE}:
                with pytest.raises(RuntimeError, match="not active"):
                    await finish(wrong)

            # Two callers race on the same phase. Only one may advance it.
            results = await asyncio.gather(
                finish(expected), finish(expected), return_exceptions=True
            )
            assert results.count(None) == 1
            assert sum(isinstance(r, RuntimeError) for r in results) == 1
            with pytest.raises(RuntimeError, match="not active"):
                await finish(expected)
            await fail_ingestion_job(sessions, job_id=job_id, phase=expected)

        saved = await latest(sessions)
        assert saved.status == IngestionJobStatus.COMPLETED
        assert saved.phase == (passes[-1] if passes else phase.SYNCHRONIZE)
        assert saved.finished_at >= saved.started_at == before.started_at
        assert saved.inventory_complete == (not local)
        assert saved.attempts == before.attempts == 1
        assert (await get_article_scan_result(sessions, job_id)).items == report.items

    run(verify())


@pytest.mark.parametrize("mode", list(IngestionMode))
def test_systemic_failure(database, mode):
    run, sessions = database

    async def verify():
        route = resolve_phases(mode)
        job_id = await start_ingestion_job(
            sessions, mode=mode, initial_phase=route[0], page_size=2
        )
        if len(route) > 1:
            async with client_for(pages([record(17)])) as client:
                await synchronize_articles(sessions, client, job_id=job_id)
            for phase in route[1:-1]:
                await finish_processing_phase(sessions, job_id=job_id, phase=phase)
        before = await latest(sessions)
        report = await get_article_scan_result(sessions, job_id)
        await fail_ingestion_job(sessions, job_id=job_id, phase=route[-1])
        failed = await latest(sessions)
        assert failed.phase == before.phase == route[-1]
        assert failed.status == IngestionJobStatus.FAILED
        assert failed.finished_at >= failed.started_at == before.started_at
        assert failed.inventory_complete == before.inventory_complete
        assert failed.attempts == before.attempts == 1
        assert failed.next_page == before.next_page
        assert (await get_article_scan_result(sessions, job_id)).items == report.items
        await fail_ingestion_job(sessions, job_id=job_id, phase=route[-1])
        assert (await latest(sessions)).finished_at == failed.finished_at
        if route[-1] != IngestionPhase.SYNCHRONIZE:
            with pytest.raises(RuntimeError, match="not active"):
                await finish_processing_phase(sessions, job_id=job_id, phase=route[-1])

    run(verify())


def test_ingestion_fixture_preserves_registry(database):
    from src.embeddings.models.embeddings import EmbeddingModel

    run, sessions = database

    async def verify():
        async with sessions() as session:
            models = (await session.exec(select(EmbeddingModel))).all()
            (plain,) = [
                m
                for m in models
                if m.configuration.get("document_input") == "plain_chunk_text"
            ]
            (selected,) = [
                m for m in models if m.configuration_key == "openai-large-v1"
            ]
            assert plain.configuration_key is None and plain.id != selected.id
            assert selected.configuration["input_format_version"] == "v1"

    run(verify())


@pytest.mark.parametrize("confirmed", [True, False])
def test_article_route_dispatch(database, postgres_settings, confirmed):
    from src.main import create_app

    run, sessions = database
    settings = postgres_settings.model_copy(
        update={
            "authorization_secret": SecretStr("test-only"),
            "ioqs_page_size": 13,
        }
    )
    path = "/ingestion/articles"
    body = {"mode": "embed_only"}

    async def publish(job_id):
        # A separate transaction must already see job 42 when dispatch begins.
        async with client.app_state["session_factory"]() as session:
            job = await session.get(IngestionJob, job_id)
            assert job.status == IngestionJobStatus.QUEUED
            assert job.phase == IngestionPhase.EMBED and job.page_size == 13
            assert job.dispatch_attempts == 1 and job.last_dispatch_at is not None
            assert job.last_dispatch_outcome is None
        if not confirmed:
            raise ArticleDispatchError("private broker detail")

    with (
        patch("src.main.get_settings", return_value=settings),
        patch(
            "src.ingestion.services.publication.dispatch_article_ingestion",
            side_effect=publish,
        ) as dispatch,
        TestClient(create_app(), follow_redirects=False) as client,
    ):
        assert client.post(path, json=body).status_code == 401
        client.headers["Authorization"] = "test-only"
        assert client.post(path, json={}).status_code == 422
        assert run(latest(sessions)) is None
        dispatch.assert_not_awaited()

        response = client.post(path, json=body)
        job = run(latest(sessions))
        assert job.mode == IngestionMode.EMBED_ONLY and job.attempts == 0
        assert job.dispatch_attempts == 1
        assert job.last_dispatch_outcome == (
            "confirmed" if confirmed else "unconfirmed"
        )
        if confirmed:
            assert response.status_code == 202 and response.json() == {"job_id": job.id}
        else:
            assert response.status_code == 503
            assert response.json()["detail"]["job_id"] == job.id
            assert "private broker detail" not in response.text

        # A second request cannot publish a second message for queued job 42.
        assert client.post(path, json=body).status_code == 409
        dispatch.assert_awaited_once_with(job.id)
        assert run(latest(sessions)).id == job.id


@pytest.mark.parametrize("outcome", ["confirmed", "rejected", "unconfirmed"])
def test_dispatch_result_ordering(database, outcome):
    run, sessions = database

    async def verify():
        job_id = await start_ingestion_job(
            sessions,
            mode=IngestionMode.SYNC_ONLY,
            initial_phase=IngestionPhase.SYNCHRONIZE,
            page_size=10,
            queue_only=True,
        )
        # Recovery reserved attempt 2 and a worker started before Redis replied.
        async with sessions.begin() as session:
            job = await session.get(IngestionJob, job_id)
            job.dispatch_attempts = 2
            job.recovery_attempts = 1
            job.last_recovery_at = job.last_dispatch_at = datetime.now(UTC)
            job.status = IngestionJobStatus.RUNNING
            job.started_at = datetime.now(UTC)
            job.attempts = 1
        before = (await latest(sessions)).model_dump()
        await record_dispatch_outcome(
            sessions,
            job_id=job_id,
            dispatch_attempt=1,
            outcome="rejected",
        )
        assert (await latest(sessions)).model_dump() == before

        # Only the first result for attempt 2 can fill the empty outcome.
        for result in (outcome, "rejected", "confirmed"):
            await record_dispatch_outcome(
                sessions,
                job_id=job_id,
                dispatch_attempt=2,
                outcome=result,
            )
            assert (await latest(sessions)).model_dump() == {
                **before,
                "last_dispatch_outcome": outcome,
            }

    run(verify())


def test_recovery_reservation_boundaries(database, postgres_settings):
    run, sessions = database
    settings = postgres_settings.model_copy(
        update={
            "ingestion_recovery_grace_seconds": 17,
            "ingestion_recovery_cooldown_seconds": 29,
        }
    )

    async def verify():
        job_id = await start_ingestion_job(
            sessions,
            mode=IngestionMode.EMBED_ONLY,
            initial_phase=IngestionPhase.EMBED,
            page_size=13,
            queue_only=True,
        )
        await record_dispatch_outcome(
            sessions,
            job_id=job_id,
            dispatch_attempt=1,
            outcome="unconfirmed",
        )
        before = (await latest(sessions)).model_dump()
        eligible = before["created_at"] + timedelta(seconds=17)
        tick = timedelta(microseconds=1)

        async def reserve():
            return await reserve_job_recovery(
                sessions, settings=settings, job_id=job_id
            )

        with patch("src.ingestion.services.delivery.datetime") as clock:
            clock.now.return_value = eligible - tick
            assert await reserve() is None
            assert (await latest(sessions)).model_dump() == before

            # Two operators reach the grace boundary together. Only one gets attempt 2.
            clock.now.return_value = eligible
            results = await asyncio.gather(reserve(), reserve())
            assert results.count(2) == results.count(None) == 1
            assert (await latest(sessions)).model_dump() == {
                **before,
                "dispatch_attempts": 2,
                "recovery_attempts": 1,
                "last_recovery_at": eligible,
                "last_dispatch_at": eligible,
                "last_dispatch_outcome": None,
            }

            # Rejection by Redis still consumes the full 29-second cooldown.
            await record_dispatch_outcome(
                sessions,
                job_id=job_id,
                dispatch_attempt=2,
                outcome="rejected",
            )
            saved = (await latest(sessions)).model_dump()
            boundary = eligible + timedelta(seconds=29)
            clock.now.return_value = boundary - tick
            assert await reserve() is None
            assert (await latest(sessions)).model_dump() == saved
            clock.now.return_value = boundary
            assert await reserve() == 3
            assert (await latest(sessions)).model_dump() == {
                **before,
                "dispatch_attempts": 3,
                "recovery_attempts": 2,
                "last_recovery_at": boundary,
                "last_dispatch_at": boundary,
                "last_dispatch_outcome": None,
            }

    run(verify())


@pytest.mark.parametrize(
    "reason",
    [
        "missing",
        "foreign",
        "running",
        "failed",
        "completed",
        "cancelled",
        "attempts",
        "started_at",
        "finished_at",
        "cancellation_requested_at",
        "cancelled_at",
    ],
)
def test_ineligible_recovery_reservation(database, postgres_settings, reason):
    run, sessions = database

    async def verify():
        settings = postgres_settings.model_copy(
            update={"ingestion_recovery_grace_seconds": 60}
        )
        created = datetime.now(UTC) - timedelta(minutes=5)
        # Isolate each reason so a terminal status cannot mask a missing timestamp guard.
        async with sessions.begin() as session:
            job = IngestionJob(
                source_type=SourceType.ARTICLE,
                status=IngestionJobStatus.QUEUED,
                phase=IngestionPhase.SYNCHRONIZE,
                mode=IngestionMode.SYNC_ONLY,
                page_size=13,
                created_at=created,
                dispatch_attempts=1,
                last_dispatch_at=created,
                last_dispatch_outcome="unconfirmed",
            )
            if reason == "foreign":
                job.source_type = SourceType.TAG
            elif reason == "attempts":
                job.attempts = 1
            elif reason.endswith("_at"):
                setattr(job, reason, created)
            elif reason != "missing":
                job.status = IngestionJobStatus(reason)
            session.add(job)
        before = (await latest(sessions)).model_dump()
        target = before["id"] + int(reason == "missing")
        result = await reserve_job_recovery(sessions, settings=settings, job_id=target)
        assert result is None
        assert (await latest(sessions)).model_dump() == before

    run(verify())


@pytest.mark.parametrize("outcome", ["confirmed", "rejected", "unconfirmed"])
def test_recovery_endpoint(database, postgres_settings, outcome):
    from src.core.config.dependencies import get_request_settings
    from src.core.persistence.dependencies import get_session_factory
    from src.ingestion.services.dispatch import ArticleDispatchRejectedError
    from src.main import create_app

    run, sessions = database
    settings = postgres_settings.model_copy(
        update={
            "authorization_secret": SecretStr("test-only"),
            "ingestion_recovery_grace_seconds": 17,
            "ingestion_recovery_cooldown_seconds": 60,
        }
    )

    async def verify():
        job_id = await start_ingestion_job(
            sessions,
            mode=IngestionMode.EMBED_ONLY,
            initial_phase=IngestionPhase.EMBED,
            page_size=13,
            queue_only=True,
        )
        await record_dispatch_outcome(
            sessions,
            job_id=job_id,
            dispatch_attempt=1,
            outcome="unconfirmed",
        )
        before = (await latest(sessions)).model_dump()
        now = before["created_at"] + timedelta(seconds=17)

        async def publish(target):
            # A separate session must see committed reservation 2 even while the
            # competing recovery locks job 42 to check its cooldown.
            async with sessions.begin() as session:
                job = await session.get(IngestionJob, target)
                assert job.dispatch_attempts == 2 and job.recovery_attempts == 1
                assert job.last_dispatch_outcome is None
            if outcome == "rejected":
                raise ArticleDispatchRejectedError()
            if outcome == "unconfirmed":
                raise ArticleDispatchError()

        with (
            patch("src.main.get_settings", return_value=settings),
            patch("src.ingestion.services.delivery.datetime") as clock,
            patch(
                "src.ingestion.services.publication.dispatch_article_ingestion",
                side_effect=publish,
            ) as dispatch,
        ):
            app = create_app()
            app.dependency_overrides[get_request_settings] = lambda: settings
            app.dependency_overrides[get_session_factory] = lambda: sessions
            path = f"/ingestion/articles/jobs/{job_id}/recover"
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "test-only"},
            ) as client:
                clock.now.return_value = now - timedelta(microseconds=1)
                assert (await client.post(path)).status_code == 409
                clock.now.return_value = now
                # Both requests target the same ID. Only one can reserve attempt 2.
                responses = await asyncio.gather(client.post(path), client.post(path))
                assert sum(r.status_code == 409 for r in responses) == 1
                result = next(r for r in responses if r.status_code != 409)
                if outcome == "confirmed":
                    assert result.status_code == 202 and result.json() == {
                        "job_id": job_id
                    }
                else:
                    assert result.status_code == 503
                    assert result.json()["detail"]["dispatch_outcome"] == outcome
                    assert result.json()["detail"]["job_id"] == job_id
                assert (await client.post(path)).status_code == 409
                dispatch.assert_awaited_once_with(job_id)

        async with sessions() as session:
            (job,) = (await session.exec(select(IngestionJob))).all()
            assert job.model_dump() == {
                **before,
                "dispatch_attempts": 2,
                "recovery_attempts": 1,
                "last_dispatch_at": now,
                "last_recovery_at": now,
                "last_dispatch_outcome": outcome,
            }

    run(verify())


@pytest.mark.parametrize(
    "state", ["queued", "running", "completed", "failed", "foreign"]
)
def test_cancellation_endpoint(database, postgres_settings, state):
    from src.core.config.dependencies import get_request_settings
    from src.core.persistence.dependencies import get_session_factory
    from src.main import create_app

    run, sessions = database
    settings = postgres_settings.model_copy(
        update={"authorization_secret": SecretStr("test-only")}
    )

    async def verify():
        async with sessions.begin() as session:
            session.add(
                IngestionJob(
                    source_type=(
                        SourceType.TAG if state == "foreign" else SourceType.ARTICLE
                    ),
                    status=(
                        IngestionJobStatus.QUEUED
                        if state == "foreign"
                        else IngestionJobStatus(state)
                    ),
                    phase=IngestionPhase.SYNCHRONIZE,
                    mode=IngestionMode.SYNC_ONLY,
                    page_size=13,
                    created_at=datetime.now(UTC),
                )
            )
        before = (await latest(sessions)).model_dump()
        job_id = before["id"]
        path = f"/ingestion/articles/jobs/{job_id}/cancel"
        with patch("src.main.get_settings", return_value=settings):
            app = create_app()
            app.dependency_overrides[get_request_settings] = lambda: settings
            app.dependency_overrides[get_session_factory] = lambda: sessions
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client:
                assert (await client.post(path)).status_code == 401
                client.headers["Authorization"] = "test-only"
                assert (await client.post(path, json={})).status_code == 422
                assert (await client.post(path + "?mode=full")).status_code == 422
                assert (
                    await client.post(f"/ingestion/articles/jobs/{job_id + 1}/cancel")
                ).status_code == 409
                assert (await latest(sessions)).model_dump() == before
                result = await client.post(path)
                after = (await latest(sessions)).model_dump()
                if state not in ("queued", "running"):
                    assert result.status_code == 409 and after == before
                    return
                requested = after["cancellation_requested_at"]
                assert requested is not None
                expected = {**before, "cancellation_requested_at": requested}
                if state == "queued":
                    expected.update(
                        status=IngestionJobStatus.CANCELLED,
                        finished_at=requested,
                        cancelled_at=requested,
                    )
                assert result.status_code == 202
                assert result.json() == {
                    "job_id": job_id,
                    "status": expected["status"].value,
                }
                assert after == expected
                # A second click cannot move the first request time or reopen a cancelled job.
                assert (await client.post(path)).status_code == (
                    409 if state == "queued" else 202
                )
                assert (await latest(sessions)).model_dump() == after

    run(verify())


@pytest.mark.parametrize("mode", list(IngestionMode))
def test_replacement_endpoint(database, postgres_settings, mode):
    from src.core.config.dependencies import get_request_settings
    from src.core.persistence.dependencies import get_session_factory
    from src.ingestion.services.dispatch import ArticleDispatchRejectedError
    from src.main import create_app

    run, sessions = database
    settings = postgres_settings.model_copy(
        update={
            "authorization_secret": SecretStr("test-only"),
            "ioqs_page_size": 17,
        }
    )

    async def verify():
        now = datetime.now(UTC)
        async with sessions.begin() as session:
            old = IngestionJob(
                source_type=SourceType.ARTICLE,
                mode=mode,
                phase=resolve_phases(mode)[-1],
                status=IngestionJobStatus.FAILED,
                attempts=1,
                next_page=4,
                page_size=13,
                dispatch_attempts=3,
                last_dispatch_at=now,
                last_dispatch_outcome="confirmed",
                recovery_attempts=2,
                last_recovery_at=now,
                created_at=now,
                started_at=now,
                finished_at=now,
            )
            session.add(old)
            await session.flush()
            old_id = old.id
            session.add(
                IngestionJobItem(
                    job_id=old_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=17,
                    title="مقال 17",
                    failed=True,
                    failed_phase=old.phase,
                )
            )
            invalid = []
            for state in IngestionJobStatus:
                # Include a failed job of another resource alongside ineligible articles.
                other = IngestionJob(
                    source_type=(
                        SourceType.TAG
                        if state == IngestionJobStatus.FAILED
                        else SourceType.ARTICLE
                    ),
                    mode=mode,
                    phase=old.phase,
                    status=state,
                    page_size=13,
                    created_at=now,
                )
                session.add(other)
                await session.flush()
                invalid.append(other.id)

        async def history():
            async with sessions() as session:
                jobs = (await session.exec(select(IngestionJob))).all()
                items = (await session.exec(select(IngestionJobItem))).all()
                return {j.id: j.model_dump() for j in jobs}, [
                    i.model_dump() for i in items
                ]

        before = await history()
        path = f"/ingestion/articles/jobs/{old_id}/replace"
        with patch("src.main.get_settings", return_value=settings):
            app = create_app()
        app.dependency_overrides[get_request_settings] = lambda: settings
        app.dependency_overrides[get_session_factory] = lambda: sessions

        async def publish(job_id):
            # The replacement must be committed before publication.
            new = await latest(sessions)
            assert new.id == job_id and job_id != old_id
            assert new.status == IngestionJobStatus.QUEUED and new.mode == mode
            assert new.phase == resolve_phases(mode)[0] and new.page_size == 17
            assert new.attempts == 0 and new.dispatch_attempts == new.next_page == 1
            # Only the mode survives replacement, even after two recoveries.
            assert new.recovery_attempts == 0 and new.last_recovery_at is None
            assert (
                new.last_dispatch_at is not None and new.last_dispatch_outcome is None
            )
            assert new.cancellation_requested_at is None and new.cancelled_at is None
            assert new.expected_total is None and not new.inventory_complete
            assert new.embedding_model_id is None
            assert new.finished_at is None and new.started_at is None
            if mode == IngestionMode.SYNC_ONLY:
                raise ArticleDispatchRejectedError()
            if mode == IngestionMode.EMBED_ONLY:
                raise ArticleDispatchError()

        with patch(
            "src.ingestion.services.publication.dispatch_article_ingestion",
            side_effect=publish,
        ) as dispatch:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "test-only"},
            ) as client:
                assert (await client.post(path, json={})).status_code == 422
                assert (await client.post(path + "?mode=full")).status_code == 422
                for target in [*invalid, max(invalid) + 1]:
                    response = await client.post(
                        f"/ingestion/articles/jobs/{target}/replace"
                    )
                    assert response.status_code == 409
                    assert "not eligible" in response.json()["detail"]
                assert (await client.post(path)).status_code == 409
                assert await history() == before
                dispatch.assert_not_awaited()

                # End the two active fixtures before competing admissions.
                async with sessions.begin() as session:
                    for target in invalid:
                        job = await session.get(IngestionJob, target)
                        if job.status in (
                            IngestionJobStatus.RUNNING,
                            IngestionJobStatus.QUEUED,
                        ):
                            job.status = IngestionJobStatus.COMPLETED
                            job.finished_at = now
                jobs, items = await history()
                responses = await asyncio.gather(client.post(path), client.post(path))
                assert sum(r.status_code == 409 for r in responses) == 1
                result = next(r for r in responses if r.status_code != 409)
                new = await latest(sessions)
                dispatch.assert_awaited_once_with(new.id)
                outcome = {
                    IngestionMode.SYNC_ONLY: "rejected",
                    IngestionMode.EMBED_ONLY: "unconfirmed",
                }.get(mode, "confirmed")
                assert new.last_dispatch_outcome == outcome
                if outcome == "confirmed":
                    assert result.status_code == 202 and result.json() == {
                        "job_id": new.id
                    }
                else:
                    assert result.status_code == 503
                    assert result.json()["detail"]["job_id"] == new.id
                    assert result.json()["detail"]["dispatch_outcome"] == outcome
                assert await history() == ({**jobs, new.id: new.model_dump()}, items)

    run(verify())


def test_recovery_across_restart_and_claim(database, postgres_settings):
    run, sessions = database

    async def verify():
        job_id = await start_ingestion_job(
            sessions,
            mode=IngestionMode.EMBED_ONLY,
            initial_phase=IngestionPhase.EMBED,
            page_size=10,
            queue_only=True,
        )
        created = (await latest(sessions)).created_at
        # Fresh pools read the previous reservation from PostgreSQL after each restart.
        with patch("src.ingestion.services.delivery.datetime") as clock:
            for attempt in range(2, 6):
                engine = create_database_engine(postgres_settings)
                fresh = create_session_factory(engine)
                try:
                    boundary = created + timedelta(seconds=60 * (attempt - 1))
                    clock.now.return_value = boundary - timedelta(microseconds=1)
                    assert (
                        await reserve_job_recovery(
                            fresh,
                            settings=postgres_settings,
                            job_id=job_id,
                        )
                        is None
                    )
                    clock.now.return_value = boundary
                    assert (
                        await reserve_job_recovery(
                            fresh,
                            settings=postgres_settings,
                            job_id=job_id,
                        )
                        == attempt
                    )
                finally:
                    await engine.dispose()

            # At minute five a delivery can win either side of the reservation lock.
            clock.now.return_value = created + timedelta(minutes=5)
            reserved, claimed = await asyncio.gather(
                reserve_job_recovery(
                    sessions, settings=postgres_settings, job_id=job_id
                ),
                claim_delivery(sessions, job_id=job_id, source_type=SourceType.ARTICLE),
            )
            assert reserved in (None, 6) and claimed is not None
            saved = await latest(sessions)
            assert saved.status == IngestionJobStatus.RUNNING and saved.attempts == 1
            assert saved.dispatch_attempts == (reserved or 5)
            assert saved.recovery_attempts == saved.dispatch_attempts - 1
            clock.now.return_value += timedelta(minutes=1)
            assert (
                await reserve_job_recovery(
                    sessions,
                    settings=postgres_settings,
                    job_id=job_id,
                )
                is None
            )
            assert (
                await claim_delivery(
                    sessions, job_id=job_id, source_type=SourceType.ARTICLE
                )
                is None
            )

    run(verify())
