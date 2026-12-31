from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import pytest

from src.articles.clients.ioqs import IOQSPaginationError
from src.articles.models.storage import (
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.repositories.articles import (
    get_article_by_upstream_id,
    get_article_inventory,
)
from src.articles.schemas.ioqs import IOQSArticle
from src.articles.services.handler import ArticleHandler
from src.articles.services.lifecycle import MirrorAction
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    mirror_article,
)
from src.articles.services.scan_reports import get_article_scan_result
from src.articles.tests.ingestion.ioqs import VERSION, record, scan
from src.ingestion.schemas.resources import ResourceInput
from src.ingestion.services.resources import ordered_inputs
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel

DELETED = "2021-01-01T00:00:00Z"
FUTURE = "2099-01-01T00:00:00Z"


async def stored(sessions, identity):
    async with sessions() as session:
        return await get_article_by_upstream_id(session, identity)


def test_all_actions_and_historical_titles(database):
    run, sessions = database
    first = run(
        scan(
            sessions,
            record(1),
            record(2),
            record(3),
            record(4),
            record(5, deleted_at=DELETED),
            record(6),
        )
    )
    assert first.inserted == first.observed == 6
    assert first.by_action()[MirrorAction.RESTORE] == ()
    assert run(stored(sessions, 5)).indexing_status == ArticleIndexingStatus.SKIPPED
    result = run(
        scan(
            sessions,
            record(1, name="جديد", updated_at=FUTURE),
            record(2, name="unchanged observation"),
            record(3, deleted_at=DELETED),
            record(4, name="stale observation", updated_at="2019-01-01T00:00:00Z"),
            record(5, updated_at=None),
            record(2**33),
        )
    )
    assert first.job_id != result.job_id
    assert result.inventory_complete and result.pages == 3
    assert isinstance(result.items, tuple) and isinstance(result.missing, tuple)
    assert result.observed == 6 and result.missing_count == 1
    assert run(stored(sessions, 6)) is None
    assert result.missing[0].title == record(6)["name"]
    assert result.missing[0].snapshot.article_id == first.items[5].article_id
    groups = result.by_action()
    assert set(groups) == set(MirrorAction)
    assert all(
        isinstance(group, tuple) and len(group) == 1 for group in groups.values()
    )
    assert (
        result.inserted
        == result.updated
        == result.unchanged
        == result.soft_deleted
        == result.stale
        == result.restored
        == 1
    )
    assert groups[MirrorAction.INSERT][0].article_id == run(stored(sessions, 2**33)).id
    assert (
        groups[MirrorAction.UPDATE][0].title == run(stored(sessions, 1)).name == "جديد"
    )
    assert groups[MirrorAction.UNCHANGED][0].title == "unchanged observation"
    assert groups[MirrorAction.STALE][0].title == "stale observation"
    for identity in (2, 4):
        assert run(stored(sessions, identity)).name == record(identity)["name"]
    assert run(get_article_scan_result(sessions, first.job_id)) == first
    with pytest.raises(FrozenInstanceError):
        result.pages = 0
    with pytest.raises(FrozenInstanceError):
        result.items[0].title = "changed"


def test_local_cutoff_and_future_replay(database):
    run, sessions = database
    run(scan(sessions, record(1)))
    old = run(stored(sessions, 1))
    assert old.updated_at == datetime.fromisoformat(VERSION)
    # A newer upstream revision at or below the local cutoff is intentionally ignored.
    for micros in (-1, 0, 1):
        version = old.last_ingestion_time + timedelta(microseconds=micros)
        result = run(scan(sessions, record(1, updated_at=version.isoformat())))
        if micros <= 0:
            assert result.unchanged == 1
            assert (
                run(stored(sessions, 1)).last_ingestion_time == old.last_ingestion_time
            )
        else:
            assert result.updated == 1
            assert run(stored(sessions, 1)).updated_at == version
    assert run(scan(sessions, record(1, updated_at=FUTURE))).updated == 1
    assert run(scan(sessions, record(1, updated_at=FUTURE))).unchanged == 1


@pytest.mark.parametrize("updated_at", [None, VERSION, FUTURE])
def test_restore_and_delayed_writes(database, updated_at):
    run, sessions = database

    async def verify():
        await scan(sessions, record(1))
        async with sessions() as session:
            live = (await get_article_inventory(session))[1]
        tombstone = record(1, deleted_at=DELETED)
        assert (await scan(sessions, tombstone)).soft_deleted == 1
        assert (await scan(sessions, tombstone)).unchanged == 1
        async with sessions() as session:
            deleted = (await get_article_inventory(session))[1]
        incoming = record(1, updated_at=updated_at, enabled=0)
        with pytest.raises(ArticleSnapshotConflict):
            async with sessions.begin() as session:
                await mirror_article(
                    session,
                    ArticleHandler().map_record(IOQSArticle.model_validate(incoming)),
                    live,
                )
        assert (await scan(sessions, incoming)).restored == 1
        article = await stored(sessions, 1)
        assert article.id == live.article_id and article.enabled is False
        assert (
            article.deleted_at
            is article.cleaned_html
            is article.active_generation_id
            is None
        )
        assert article.indexing_status == ArticleIndexingStatus.PENDING
        assert article.updated_at == (
            datetime.fromisoformat(updated_at) if updated_at else None
        )
        assert (await scan(sessions, incoming)).unchanged == 1
        with pytest.raises(ArticleSnapshotConflict):
            async with sessions.begin() as session:
                await mirror_article(
                    session,
                    ArticleHandler().map_record(IOQSArticle.model_validate(tombstone)),
                    deleted,
                )

    run(verify())


@pytest.mark.parametrize("change", ["update", "soft_delete", "hard_delete"])
def test_cleanup_preserves_history(database, change):
    run, sessions = database

    async def verify():
        original = await scan(sessions, record(1))
        now = datetime.now(UTC)
        async with sessions.begin() as session:
            article = await get_article_by_upstream_id(session, 1)
            assert article is not None and article.id is not None
            generation = DocumentGeneration(
                source_type=SourceType.ARTICLE,
                source_id=article.id,
                status=DocumentGenerationStatus.COMPLETE,
                expected_chunk_count=1,
                persisted_chunk_count=1,
                created_at=now,
                completed_at=now,
            )
            model = EmbeddingModel(
                provider="fixture",
                model_name="test",
                dimensions=3,
                version="1",
                configuration={},
            )
            session.add_all([generation, model])
            await session.flush()
            assert generation.id is not None and model.id is not None
            article.active_generation_id = generation.id
            article.cleaned_html = "<p>text</p>"
            article.indexing_status = ArticleIndexingStatus.INDEXED
            chunk = DocumentChunk(
                generation_id=generation.id,
                source_type=SourceType.ARTICLE,
                source_id=article.id,
                chunk_index=0,
                content="text",
            )
            session.add(chunk)
            await session.flush()
            assert chunk.id is not None
            session.add(
                ChunkEmbedding(
                    chunk_id=chunk.id,
                    embedding_model_id=model.id,
                    embedding=[1.0, 0.0, 0.0],
                )
            )
        assert (await scan(sessions, record(1))).unchanged == 1
        if change == "hard_delete":
            with pytest.raises(IOQSPaginationError):
                await scan(sessions)
        async with sessions() as session:
            same = await get_article_by_upstream_id(session, 1)
            assert same is not None
            assert same.indexing_status == ArticleIndexingStatus.INDEXED
            assert same.active_generation_id == generation.id
            assert same.cleaned_html == "<p>text</p>"
            assert await session.get(DocumentChunk, chunk.id) is not None
            assert (
                await session.get(DocumentGeneration, generation.id)
            ).status == DocumentGenerationStatus.COMPLETE
            assert await session.get(ChunkEmbedding, (chunk.id, model.id)) is not None
        if change == "hard_delete":
            missing = await scan(sessions, record(2))
            assert missing.missing_count == 1 and missing.inventory_complete
            assert await stored(sessions, 1) is None
            assert await get_article_scan_result(sessions, missing.job_id) == missing
        else:
            update = change == "update"
            await scan(
                sessions,
                (
                    record(1, updated_at=FUTURE)
                    if update
                    else record(1, deleted_at=DELETED)
                ),
            )
            changed = await stored(sessions, 1)
            assert changed.active_generation_id is changed.cleaned_html is None
            assert changed.indexing_status == (
                ArticleIndexingStatus.PENDING
                if update
                else ArticleIndexingStatus.SKIPPED
            )
        async with sessions() as session:
            assert await session.get(ChunkEmbedding, (chunk.id, model.id)) is None
            assert await session.get(DocumentChunk, chunk.id) is None
            assert (
                await session.get(DocumentGeneration, generation.id)
            ).status == DocumentGenerationStatus.RETIRED
        assert await get_article_scan_result(sessions, original.job_id) == original

    run(verify())


def test_article_fields_survive_mirroring(database) -> None:
    run, sessions = database
    # Upstream 817 is unrelated to the database-assigned article_id.
    original = record(
        817,
        description=None,
        created_at=None,
        updated_at=None,
        parent=31,
        seq=7,
        series=4,
        enabled=1,
    )
    report = run(scan(sessions, original))
    article = run(stored(sessions, 817))
    assert article is not None and article.id is not None
    assert report.items[0].article_id == article.id
    assert article.name == "مقال 817"
    assert article.description is article.created_at is article.updated_at is None
    assert (article.parent, article.seq, article.series, article.enabled) == (
        31,
        7,
        4,
        True,
    )

    revised = record(817, name="عنوان جديد", updated_at=FUTURE, seq=None, series=None)
    report = run(scan(sessions, revised))
    saved = run(stored(sessions, 817))
    assert saved is not None and saved.id == article.id
    assert report.updated == 1
    assert (saved.name, saved.description) == ("عنوان جديد", "<p>نص</p>")
    assert saved.updated_at == datetime.fromisoformat(FUTURE)
    assert saved.created_at == datetime.fromisoformat(VERSION)
    assert saved.parent is saved.seq is saved.series is None
    assert saved.enabled is False


def test_overlapping_resource_inputs() -> None:
    class LabelHandler:
        def map_record(self, record: tuple[int, str]) -> ResourceInput[None]:
            identity, label = record
            return ResourceInput(
                source_type=SourceType.TAG,
                upstream_id=identity,
                title=label,
                html=None,
                created_at=None,
                updated_at=datetime.fromisoformat(VERSION),
                deleted_at=None,
                metadata=None,
            )

    articles = ordered_inputs(
        ArticleHandler(),
        tuple(IOQSArticle.model_validate(record(i)) for i in (818, 817)),
    )
    labels = ordered_inputs(LabelHandler(), ((818, "ثان"), (817, "أول")))
    assert [item.upstream_id for item in articles] == [817, 818]
    assert [item.upstream_id for item in labels] == [817, 818]
    by_source = {
        (item.source_type, item.upstream_id): item for item in articles + labels
    }
    assert len(by_source) == 4
    article = by_source[SourceType.ARTICLE, 817]
    label = by_source[SourceType.TAG, 817]
    assert (article.title, article.html) == ("مقال 817", "<p>نص</p>")
    assert (label.title, label.html) == ("أول", None)
