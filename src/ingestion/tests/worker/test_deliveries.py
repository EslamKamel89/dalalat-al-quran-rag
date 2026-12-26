"""Worker delivery checks with disposable PostgreSQL and an in-memory broker."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from dramatiq import Worker
from dramatiq.brokers.stub import StubBroker
from dramatiq.middleware import AsyncIO, Middleware
from sqlalchemy import event, text

from src.articles.models.storage import SourceType
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus as Status,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.ingestion.workers import worker


def queued_job(job_id, **overrides):
    fields = dict(
        id=job_id,
        source_type=SourceType.ARTICLE,
        status=Status.QUEUED,
        mode=IngestionMode.CHUNK_ONLY,
        phase=IngestionPhase.SYNCHRONIZE,
        page_size=10,
        created_at=datetime.now(UTC),
    )
    return IngestionJob(**(fields | overrides))


async def snapshot(sessions):
    # xmin catches even an UPDATE that writes back the same values.
    async with sessions() as session:
        query = text("SELECT xmin::text, * FROM ingestion_jobs ORDER BY id")
        return (await session.exec(query)).all()


def deliver_messages(settings, ids, handler, events):
    class Observer(Middleware):
        def after_ack(self, broker, message):
            events.append(("ack", message.args[0]))

    broker = StubBroker()
    broker.add_middleware(AsyncIO())
    broker.add_middleware(Observer())
    broker.declare_actor(worker.ingest_article)
    consumer = Worker(broker, worker_threads=1, worker_timeout=100)
    with (
        patch.object(worker, "execute_ingestion", handler),
        patch.object(worker, "get_settings", return_value=settings),
        patch.object(worker, "pr") as deliveries,
        patch("src.ingestion.services.jobs.pr") as claims,
    ):
        consumer.start()
        try:
            for job_id in ids:
                broker.enqueue(worker.ingest_article.message(job_id))
            broker.join("ingestion", timeout=15000, fail_fast=True)
        finally:
            consumer.stop()
        for call in deliveries.call_args_list + claims.call_args_list:
            assert set(call.args[0]) <= {"status", "job_id", "source_type"}
        return [call.args[0] for call in claims.call_args_list]


def test_ineligible_deliveries(database, postgres_settings):
    run, sessions = database
    now = datetime.now(UTC)
    # Job 42 is missing. The last queued article is an untargeted control.
    cases = [
        None,
        dict(source_type=SourceType.TAG),
        dict(source_type=SourceType.VERSE_EXPLANATION),
        dict(cancellation_requested_at=now),
        dict(attempts=1),
        dict(started_at=now),
        dict(finished_at=now),
        dict(cancelled_at=now),
    ]
    cases.extend(dict(status=s) for s in Status if s != Status.QUEUED)
    ids = range(42, 42 + len(cases))

    async def seed():
        async with sessions.begin() as session:
            for job_id, changes in zip(ids, cases, strict=True):
                if changes is not None:
                    session.add(queued_job(job_id, **changes))
            session.add(queued_job(ids.stop))

    run(seed())
    before = run(snapshot(sessions))
    events = []
    handler = AsyncMock()
    claims = deliver_messages(postgres_settings, ids, handler, events)
    handler.assert_not_called()
    assert events == [("ack", key) for key in ids]
    assert claims == [dict(status="claim_skipped", job_id=key) for key in ids]
    assert run(snapshot(sessions)) == before


async def verify_claim(factory, *, job_id, mode, settings):
    # A second session must see the committed claim before the handler runs.
    async with factory() as session:
        saved = await session.get(IngestionJob, 42)
        assert saved.status == Status.RUNNING and saved.attempts == 1
        assert saved.id == job_id and saved.started_at is not None
        assert saved.mode == mode == IngestionMode.CHUNK_ONLY


def test_handoff_and_acknowledgement(database, postgres_settings):
    run, sessions = database
    events = []

    async def seed():
        async with sessions.begin() as session:
            session.add(queued_job(42))

    async def handler(factory, *, job_id, mode, settings):
        assert settings is postgres_settings
        await verify_claim(factory, job_id=job_id, mode=mode, settings=settings)
        events.append(("handler", job_id))

    run(seed())
    claims = deliver_messages(postgres_settings, [42, 42], handler, events)
    assert events == [("handler", 42), ("ack", 42), ("ack", 42)]
    assert [c["status"] for c in claims] == ["claimed", "claim_skipped"]


def test_failed_commit_prevents_handoff(database):
    run, sessions = database

    def reject_commit(connection):
        raise RuntimeError("commit blocked")

    async def check():
        async with sessions.begin() as session:
            session.add(queued_job(42))
        before = await snapshot(sessions)
        event.listen(
            sessions.kw["bind"].sync_engine, "commit", reject_commit, once=True
        )
        with patch.object(worker, "execute_ingestion", AsyncMock()) as handler:
            with pytest.raises(RuntimeError, match="commit blocked"):
                await worker.handle_delivery(
                    sessions, job_id=42, source_type=SourceType.ARTICLE
                )
            handler.assert_not_called()
        assert await snapshot(sessions) == before

    run(check())


def test_competing_deliveries(database):
    run, sessions = database

    async def deliver():
        await worker.handle_delivery(
            sessions, job_id=42, source_type=SourceType.ARTICLE
        )

    async def check():
        async with sessions.begin() as session:
            session.add(queued_job(42))
        with patch.object(
            worker, "execute_ingestion", AsyncMock(side_effect=verify_claim)
        ) as handler:
            # Hold job 42 until both UPDATEs are waiting, then release them together.
            async with asyncio.TaskGroup() as group:
                async with sessions.begin() as gate:
                    await gate.exec(
                        text("SELECT id FROM ingestion_jobs WHERE id=42 FOR UPDATE")
                    )
                    group.create_task(deliver())
                    group.create_task(deliver())
                    waiting = text(
                        """
                        SELECT count(*) FROM pg_stat_activity
                        WHERE datname=current_database() AND wait_event_type='Lock'
                        AND query ILIKE 'UPDATE ingestion_jobs%'
                        AND cardinality(pg_blocking_pids(pid))>0
                    """
                    )
                    async with asyncio.timeout(5):
                        while await gate.scalar(waiting) != 2:
                            await gate.exec(text("SELECT pg_stat_clear_snapshot()"))
                            await asyncio.sleep(0.02)
                    handler.assert_not_called()
            handler.assert_awaited_once()
            before = await snapshot(sessions)
            await deliver()
            handler.assert_awaited_once()
            assert await snapshot(sessions) == before

    run(check())


def test_registered_actor_policy():
    broker = worker.get_ingestion_broker()
    assert broker is worker.broker
    assert broker.get_declared_actors() == {"ingest_article"}
    actor = broker.get_actor("ingest_article")
    assert actor is worker.ingest_article and actor.queue_name == "ingestion"
    assert actor.options["max_retries"] == 0
    assert actor.options["time_limit"] == float("inf")
    assert sum(isinstance(item, AsyncIO) for item in broker.middleware) == 1


def test_unsupported_resource_prevents_claim():
    with patch.object(worker, "claim_delivery") as claim:
        for resource in (SourceType.TAG, SourceType.VERSE_EXPLANATION):
            with pytest.raises(NotImplementedError):
                asyncio.run(
                    worker.handle_delivery(AsyncMock(), job_id=42, source_type=resource)
                )
        claim.assert_not_awaited()


def test_delivery_resource_lifetime():
    async def check():
        engines = [AsyncMock() for _ in range(4)]
        factories = [object() for _ in range(3)]
        with (
            patch.object(worker, "create_database_engine", side_effect=engines),
            patch.object(
                worker,
                "create_session_factory",
                side_effect=[*factories, ValueError("setup")],
            ) as create,
            patch.object(
                worker,
                "handle_delivery",
                side_effect=[None, RuntimeError("failure"), asyncio.CancelledError()],
            ) as handle,
        ):
            # Job 42 succeeds. Jobs 43–45 fail, are cancelled or fail during setup.
            for index, error in enumerate(
                (None, RuntimeError, asyncio.CancelledError, ValueError)
            ):
                job_id = 42 + index
                delivery = worker.process_delivery(
                    job_id, source_type=SourceType.ARTICLE
                )
                if error is None:
                    await delivery
                else:
                    with pytest.raises(error):
                        await delivery
                create.assert_called_with(engines[index])
                engines[index].dispose.assert_awaited_once_with()
                if index < len(factories):
                    handle.assert_awaited_with(
                        factories[index], job_id=job_id, source_type=SourceType.ARTICLE
                    )
            assert handle.await_count == 3

    asyncio.run(check())


def test_interrupted_handoff_cannot_restart(database):
    run, sessions = database

    async def verify():
        async with sessions.begin() as session:
            session.add(queued_job(42))
        # Simulate interruption after claim commit but before the first phase.
        with patch.object(
            worker, "execute_ingestion", side_effect=asyncio.CancelledError
        ) as execute:
            with pytest.raises(asyncio.CancelledError):
                await worker.handle_delivery(
                    sessions, job_id=42, source_type=SourceType.ARTICLE
                )
            before = await snapshot(sessions)
            await worker.handle_delivery(
                sessions, job_id=42, source_type=SourceType.ARTICLE
            )
            execute.assert_awaited_once()
            assert await snapshot(sessions) == before
        async with sessions() as session:
            job = await session.get(IngestionJob, 42)
            assert job.status == Status.RUNNING and job.attempts == 1

    run(verify())
