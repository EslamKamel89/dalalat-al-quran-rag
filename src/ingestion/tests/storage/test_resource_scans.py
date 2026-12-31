"""Exercise shared job state and page transactions without enabling another actor."""

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.articles.services.lifecycle import MirrorAction
from src.articles.services.scan_reports import get_article_scan_result
from src.articles.tests.ingestion.ioqs import pages, record, scan
from src.core.config.settings import Settings
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJobItem,
    IngestionJobStatus as Status,
    IngestionMode as Mode,
    IngestionPhase as Phase,
)
from src.ingestion.repositories.job_items import (
    observed_upstream_ids,
    read_scan_history,
    read_source_history,
    ScanHistory,
)
from src.ingestion.repositories.jobs import (
    IngestionBusyError,
    active_job_id,
    get_ingestion_job,
    lock_inventory,
)
from src.ingestion.schemas.ioqs import IOQSPage, IOQSRecord
from src.ingestion.schemas.resources import ResourceInput
from src.ingestion.services.delivery import (
    record_dispatch_outcome,
    reserve_job_recovery,
)
from src.ingestion.services.job_control import (
    repair_ingestion_job,
    request_job_cancellation,
)
from src.ingestion.services.jobs import (
    claim_delivery,
    failed_job_mode,
    start_ingestion_job,
)
from src.ingestion.services.pagination import (
    inventory_pages,
    validate_page_metadata,
    IOQSPaginationError,
)
from src.ingestion.services.resources import ScanOperations
from src.ingestion.services.synchronization import synchronize_resource
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401


type Database = tuple[Callable[[Coroutine[object, object, None]], None], SessionFactory]


async def admit(
    sessions: SessionFactory, resource: SourceType, *, queued: bool = True
) -> int:
    return await start_ingestion_job(
        sessions,
        source_type=resource,
        mode=Mode.SYNC_ONLY,
        initial_phase=Phase.SYNCHRONIZE,
        page_size=2,
        queue_only=queued,
    )


@pytest.mark.parametrize("resource", [SourceType.TAG, SourceType.VERSE_EXPLANATION])
def test_independent_admission_and_operator_actions(
    database: Database, postgres_settings: Settings, resource: SourceType
) -> None:
    run, sessions = database

    async def verify() -> None:
        article = await admit(sessions, SourceType.ARTICLE, queued=False)
        other = await admit(sessions, resource)
        for kind in (SourceType.ARTICLE, resource):
            with pytest.raises(IngestionBusyError):
                await admit(sessions, kind)
        async with sessions.begin() as db:
            assert await active_job_id(db, SourceType.ARTICLE) == article
            assert await active_job_id(db, resource) == other
            job = await get_ingestion_job(db, other, resource)
            job.created_at -= timedelta(
                seconds=postgres_settings.ingestion_recovery_grace_seconds + 1
            )

        # Article controls cannot recover, claim, cancel or repair the queued job.
        assert (
            await reserve_job_recovery(
                sessions, job_id=other, settings=postgres_settings
            )
            is None
        )
        assert await request_job_cancellation(sessions, job_id=other) is None
        assert (
            await claim_delivery(sessions, job_id=other, source_type=SourceType.ARTICLE)
            is None
        )
        with pytest.raises(ValueError):
            await record_dispatch_outcome(
                sessions, job_id=other, dispatch_attempt=1, outcome="confirmed"
            )
        assert (
            await reserve_job_recovery(
                sessions, job_id=other, settings=postgres_settings, source_type=resource
            )
            == 2
        )
        await record_dispatch_outcome(
            sessions,
            job_id=other,
            dispatch_attempt=2,
            outcome="confirmed",
            source_type=resource,
        )
        assert await repair_ingestion_job(sessions, job_id=article) == Status.FAILED
        assert (
            await failed_job_mode(sessions, job_id=article, source_type=resource)
            is None
        )

        claimed = await claim_delivery(sessions, job_id=other, source_type=resource)
        assert claimed and claimed.last_dispatch_outcome == "confirmed"
        assert (
            await claim_delivery(sessions, job_id=other, source_type=resource) is None
        )
        assert await repair_ingestion_job(sessions, job_id=other) is None
        assert (
            await request_job_cancellation(sessions, job_id=other, source_type=resource)
            == Status.RUNNING
        )
        assert (
            await repair_ingestion_job(sessions, job_id=other, source_type=resource)
            == Status.CANCELLED
        )
        replacement = await admit(sessions, resource)
        assert (
            await request_job_cancellation(
                sessions, job_id=replacement, source_type=resource
            )
            == Status.CANCELLED
        )

    run(verify())


def test_resource_lock_namespaces(database: Database) -> None:
    run, sessions = database

    async def verify() -> None:
        async with sessions.begin() as first, sessions.begin() as second:
            await lock_inventory(first, SourceType.ARTICLE)
            await second.exec(select(func.set_config("lock_timeout", "2s", True)))
            await lock_inventory(second, SourceType.TAG)
            # Retain the deployed article key, with independent tag and Ayat locks.
            async with sessions.begin() as probe:
                for key, available in [(1, False), (2, False), (3, True)]:
                    stmt = select(func.pg_try_advisory_xact_lock(51001, key))
                    assert (await probe.exec(stmt)).one() is available

    run(verify())


def test_coverage_counts_only_actions_for_the_selected_job_and_resource(
    database: Database,
) -> None:
    run, sessions = database

    async def verify() -> None:
        await scan(sessions, record(816))
        report = await scan(sessions, record(817))
        async with sessions.begin() as db:
            # 816 is missing, 818 failed before the page committed, and 819
            # belongs to another resource. Only 817 proves article coverage.
            db.add(
                IngestionJobItem(
                    job_id=report.job_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=818,
                    title="Failed",
                    failed=True,
                    failed_phase=Phase.SYNCHRONIZE,
                )
            )
            db.add(
                IngestionJobItem(
                    job_id=report.job_id,
                    source_type=SourceType.TAG,
                    upstream_id=819,
                    source_id=23,
                    title="Label",
                    action=MirrorAction.INSERT,
                )
            )
            await db.flush()
            assert await observed_upstream_ids(
                db, report.job_id, SourceType.ARTICLE
            ) == {817}

    run(verify())


class Label(IOQSRecord):
    name: str


@dataclass(frozen=True)
class LabelSnapshot:
    source_id: int
    title: str
    last_ingestion_time: datetime
    deleted_at: datetime | None


class LabelHandler:
    def map_record(self, record: Label) -> ResourceInput[None]:
        return ResourceInput(
            source_type=SourceType.TAG,
            upstream_id=record.id,
            title=record.name,
            html=None,
            created_at=None,
            updated_at=datetime(2026, 1, 1, tzinfo=UTC),
            deleted_at=None,
            metadata=None,
        )


@pytest.mark.parametrize("partial", [False, True])
def test_shared_scan_with_overlapping_identities(
    database: Database, partial: bool
) -> None:
    run, sessions = database
    removed: list[int] = []

    async def verify() -> None:
        original = await scan(sessions, record(817), record(818))
        local = original.items[0].article_id
        second = original.items[1].article_id
        assert local is not None and second is not None
        job_id = await admit(sessions, SourceType.TAG, queued=False)
        # Both inventories contain 817 and 818. Only the label 818 is missing.
        responses = pages([record(817, name="وسم"), record(819), record(820)])
        if partial:
            responses[1]["data"] = [record(817)]

        async def fetch(number: int) -> IOQSPage[Label]:
            return IOQSPage[Label].model_validate(responses[number - 1])

        def validate(page: IOQSPage[Label], number: int) -> None:
            validate_page_metadata(page, number, 2, SourceType.TAG)

        async def load(db: AsyncSession) -> dict[int, LabelSnapshot]:
            now = datetime.now(UTC)
            return {
                817: LabelSnapshot(local, "قديم", now, None),
                818: LabelSnapshot(second, "قديم", now, None),
            }

        async def mirror(
            db: AsyncSession,
            incoming: ResourceInput[None],
            snapshot: LabelSnapshot | None,
        ) -> tuple[int, MirrorAction]:
            if snapshot:
                return snapshot.source_id, MirrorAction.UPDATE
            return incoming.upstream_id, MirrorAction.INSERT

        async def remove(
            db: AsyncSession, identity: int, snapshot: LabelSnapshot
        ) -> None:
            removed.append(identity)

        async def report(factory: SessionFactory, identity: int) -> ScanHistory:
            async with factory.begin() as db:
                return await read_scan_history(db, identity, SourceType.TAG)

        operations = ScanOperations(
            source_type=SourceType.TAG,
            handler=LabelHandler(),
            load_inventory=load,
            mirror=mirror,
            remove_missing=remove,
        )
        execution = synchronize_resource(
            sessions,
            job_id=job_id,
            page_size=2,
            pages=inventory_pages(fetch, validate, SourceType.TAG),
            operations=operations,
            read_report=report,
        )
        if partial:
            with pytest.raises(IOQSPaginationError):
                await execution
            saved = await report(sessions, job_id)
            assert saved.job.status == Status.FAILED and saved.job.next_page == 2
            assert (
                not saved.job.inventory_complete and not saved.missing and not removed
            )
        else:
            saved = await execution
            assert saved.job.status == Status.COMPLETED and saved.job.inventory_complete
            assert removed == [818] == [item.upstream_id for item in saved.missing]
        assert saved.observations[0].source_id == local
        assert saved.observations[0].title == "وسم"
        with pytest.raises(ValueError):
            await get_article_scan_result(sessions, job_id)
        assert await get_article_scan_result(sessions, original.job_id) == original
        async with sessions() as db:
            for resource, expected in [
                (SourceType.ARTICLE, original.job_id),
                (SourceType.TAG, job_id),
            ]:
                rows = await read_source_history(
                    db,
                    source_type=resource,
                    source_id=local,
                    upstream_id=817,
                    offset=0,
                    limit=20,
                )
                assert [item.job_id for _, item in rows] == [expected]

    run(verify())
