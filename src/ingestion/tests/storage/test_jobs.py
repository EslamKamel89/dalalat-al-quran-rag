import asyncio

import httpx
import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlmodel import col, select

from src.articles.clients.ioqs import IOQSPaginationError, IOQSRequestError
from src.articles.models.storage import SourceType
from src.articles.repositories.storage import get_article_by_upstream_id, get_article_inventory
from src.articles.schemas.ioqs import IOQSArticlePage
from src.articles.services.lifecycle import MirrorAction
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    _complete_article_synchronization,
    _fail_article_synchronization,
    get_article_scan_result,
    mirror_page,
    scan_articles,
    start_article_scan,
    synchronize_articles,
)
from src.articles.tests.ingestion.ioqs import client_for, pages, record, scan
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import set_processing_item_failure
from src.ingestion.services.ingestion import _resolve_phases
from src.ingestion.services.jobs import (
    fail_ingestion_job,
    finish_processing_phase,
    start_ingestion_job,
)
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
def test_job_start_by_mode(database, mode):
    run, sessions = database

    async def verify():
        initial = _resolve_phases(mode)[0]
        assert initial == (
            IngestionPhase.EMBED if mode == IngestionMode.EMBED_ONLY
            else IngestionPhase.SYNCHRONIZE
        )
        for phase in IngestionPhase:
            if phase != initial:
                with pytest.raises(ValueError, match="Initial ingestion phase"):
                    await start_ingestion_job(
                        sessions, mode=mode, initial_phase=phase, page_size=13
                    )
        assert await latest(sessions) is None
        job_id = await start_ingestion_job(
            sessions, mode=mode, initial_phase=initial, page_size=13
        )
        async with sessions() as session:
            job = await session.get(IngestionJob, job_id)
            assert job.source_type == SourceType.ARTICLE
            assert (job.mode, job.phase) == (mode, initial)
            assert job.status == IngestionJobStatus.RUNNING and job.attempts == 1
            assert job.created_at <= job.started_at and job.finished_at is None
            assert job.next_page == 1 and job.page_size == 13
            assert job.expected_total is None and not job.inventory_complete
            assert not (await session.exec(select(IngestionJobItem))).all()

    run(verify())


def test_competing_job_starts(database):
    run, sessions = database

    async def verify():
        results = await asyncio.gather(
            start_article_scan(sessions, 10),
            start_ingestion_job(
                sessions, mode=IngestionMode.EMBED_ONLY,
                initial_phase=IngestionPhase.EMBED, page_size=10,
            ),
            return_exceptions=True,
        )
        (error,) = [r for r in results if isinstance(r, RuntimeError)]
        assert "requires recovery" in str(error)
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
            sessions, mode=mode, initial_phase=_resolve_phases(mode)[0], page_size=2
        )
        initial = await latest(sessions)
        async with sessions() as session:
            inventory = await get_article_inventory(session)
        page = IOQSArticlePage.model_validate(pages([record(17)])[0])

        async def write(number):
            await mirror_page(
                sessions, job_id=job_id, inventory=inventory,
                page=page.model_copy(update={"current_page": number}),
            )

        local = mode == IngestionMode.EMBED_ONLY
        if not local:
            # Article 9 disappears. Its deletion and the phase change commit together.
            await write(1)
            await _complete_article_synchronization(sessions, job_id, inventory)
            await write(1)
        with pytest.raises(ValueError, match="inactive scan"):
            await write(1 if local else 2)
        with pytest.raises(RuntimeError, match="No active scan"):
            await _complete_article_synchronization(sessions, job_id, inventory)
        await _fail_article_synchronization(sessions, job_id, None)

        job = await latest(sessions)
        assert job.id == job_id and job.mode == mode
        assert job.started_at == initial.started_at and job.attempts == 1
        assert job.inventory_complete == (not local)
        if mode == IngestionMode.SYNC_ONLY:
            assert job.status == IngestionJobStatus.COMPLETED and job.finished_at
            assert job.phase == IngestionPhase.SYNCHRONIZE
        else:
            assert job.status == IngestionJobStatus.RUNNING and job.finished_at is None
            assert job.phase == (IngestionPhase.EMBED if local else IngestionPhase.PREPARE)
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
            sessions, mode=mode, initial_phase=_resolve_phases(mode)[0], page_size=2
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
                    IngestionPhase.EMBED if mode == IngestionMode.EMBED_ONLY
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
        article_id = result.items[0].article_id
        assert article_id is not None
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
                    session, **key, source_type=SourceType.ARTICLE,
                    phase=IngestionPhase.CHUNK, failed=False,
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
            session.add(IngestionJobItem(
                **key, title=original.items[0].title, source_id=source_id, local_only=True
            ))

        async def update(phase, failed, identity=source_id):
            async with sessions.begin() as session:
                await set_processing_item_failure(
                    session, **key, phase=phase, failed=failed, expected_source_id=identity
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
        for phase in (IngestionPhase.PREPARE, IngestionPhase.CHUNK, IngestionPhase.SYNCHRONIZE):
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
            sessions, mode=mode, initial_phase=_resolve_phases(mode)[0], page_size=2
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
        route = _resolve_phases(mode)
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
    from src.retrieval.models.embeddings import EmbeddingModel

    run, sessions = database

    async def verify():
        async with sessions() as session:
            models = (await session.exec(select(EmbeddingModel))).all()
            plain, = [m for m in models if m.configuration.get("document_input") == "plain_chunk_text"]
            selected, = [m for m in models if m.configuration_key == "openai-large-v1"]
            assert plain.configuration_key is None and plain.id != selected.id
            assert selected.configuration["input_format_version"] == "v1"

    run(verify())
