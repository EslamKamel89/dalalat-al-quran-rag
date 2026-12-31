"""Exercise destructive maintenance only against disposable PostgreSQL."""

import pytest
from sqlalchemy import func
from sqlmodel import col, select

from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus as State,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus as Build,
    SourceType,
)
from src.articles.repositories import generations
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.articles.tests.dashboard.test_article_indexing import indexed  # noqa: F401
from src.articles.tests.ingestion.test_vector_storage import vector_run  # noqa: F401
from src.embeddings.clients.embeddings import EmbeddingResult
from src.ingestion.models.jobs import IngestionMode
from src.auth.services.sessions import csrf_token
from src.embeddings.models.embeddings import ChunkEmbedding, EmbeddingModel
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus as Status,
)
from src.ingestion.repositories.jobs import require_idle_inventory
from src.ingestion.tests.storage.dashboard_examples import (
    JOBS,
    STAMP,
    Dashboard,
    article_job,
    attribute,
    element,
    read_page,
)
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.retrieval.models.history import RetrievalRecord

CHUNKS = "/ingestion/articles/reset-chunks"
CLEANED = "/ingestion/articles/reset-cleaned-html"
CONFIRM = {"confirmation": "RESET"}
CSRF = {"X-CSRF-Token": csrf_token("example")}


@pytest.mark.parametrize("path", [CHUNKS, CLEANED])
@pytest.mark.parametrize("screen", [JOBS, "/diagnostics/actions"])
def test_index_reset(indexed: Dashboard, path: str, screen: str) -> None:
    run, sessions, client, _ = indexed

    async def verify() -> None:
        async with sessions.begin() as db:
            first = await db.get(Article, 1)
            assert first
            first.indexing_status = State.INDEXED
            original = first.model_dump(
                exclude={"indexing_status", "cleaned_html", "active_generation_id"}
            )
            for key, state in enumerate(
                [State.SKIPPED, State.PENDING, State.CLEANED], 4
            ):
                db.add(
                    Article(
                        id=key,
                        upstream_id=100 + key,
                        name="نص",
                        indexing_status=state,
                        cleaned_html=None if state == State.PENDING else "original",
                        last_ingestion_time=STAMP,
                    )
                )
            db.add(
                RetrievalRecord(
                    id=1,
                    channel="api",
                    outcome="success",
                    question="نور",
                    matches=[{"chunk_id": 91, "score": 0.2}],
                )
            )
            db.add(article_job(Status.COMPLETED))
            await db.flush()
            db.add(
                IngestionJobItem(
                    job_id=42,
                    source_type=SourceType.ARTICLE,
                    upstream_id=100,
                    title="Original",
                    failed=True,
                )
            )

        page = await read_page(client, screen)
        form = element(page, f'form[hx-post="{path}"]')
        assert form["hx-sync"] == "this:drop" and form["hx-ext"] == "job-json"
        assert "X-CSRF-Token" in attribute(form, "hx-on::config-request")
        assert (
            element(form, 'input[name="confirmation"][required]')["pattern"] == "RESET"
        )
        assert "RESET" in attribute(element(form, 'button[type="submit"]'), ":disabled")
        assert element(form, "a")["href"] == (
            JOBS + "?page=1" if screen == JOBS else JOBS
        )
        response = await client.post(path, headers=CSRF, json=CONFIRM)
        clear = path == CLEANED
        assert response.status_code == 200
        assert response.json() == {
            "operation": "cleaned" if clear else "chunks",
            "chunks": 5,
            "embeddings": 5,
        }
        async with sessions() as db:
            rows = (await db.exec(select(Article).order_by(col(Article.id)))).all()
            assert len(rows) == 6 and rows[1].deleted_at
            assert rows[0].model_dump(include=set(original)) == original
            assert all(a.active_generation_id is None for a in rows)
            live = [a for a in rows if not a.deleted_at]
            assert [a.indexing_status for a in live] == (
                [State.PENDING] * 5
                if clear
                else [
                    State.CLEANED,
                    State.CLEANED,
                    State.SKIPPED,
                    State.PENDING,
                    State.CLEANED,
                ]
            )
            expected_html: list[str | None] = (
                [None] * 5
                if clear
                else ["CLEANED_HTML", "CLEANED_HTML", "original", None, "original"]
            )
            assert [a.cleaned_html for a in live] == expected_html
            assert set((await db.exec(select(col(DocumentChunk.id)))).all()) == {94, 95}
            assert sorted((await db.exec(select(ChunkEmbedding.chunk_id))).all()) == [
                94,
                95,
            ]
            builds = (await db.exec(select(DocumentGeneration))).all()
            assert {g.id: g.status for g in builds} == {
                72: Build.RETIRED,
                73: Build.RETIRED,
                74: Build.RETIRED,
                75: Build.BUILDING,
            }
            assert await db.get(EmbeddingModel, 801)
            assert (await db.exec(select(IngestionJob.id))).all() == [42]
            assert (await db.exec(select(IngestionJobItem.title))).one() == "Original"
            assert (await db.exec(select(RetrievalRecord.matches))).one() == [
                {"chunk_id": 91, "score": 0.2}
            ]
        client.cookies.clear()
        repeat = await client.post(
            path, headers={"Authorization": "test-only"}, json=CONFIRM
        )
        assert (
            repeat.status_code == 200
            and repeat.json()["chunks"] == repeat.json()["embeddings"] == 0
        )

    run(verify())


@pytest.mark.parametrize("path", [CHUNKS, CLEANED])
def test_reset_access_and_confirmation(indexed: Dashboard, path: str) -> None:
    run, sessions, client, backend = indexed

    async def verify() -> None:
        for payload in (
            {},
            {"confirmation": True},
            {"confirmation": "reset"},
            {"confirmation": " RESET"},
            {**CONFIRM, "clear_html": True},
        ):
            assert (
                await client.post(path, headers=CSRF, json=payload)
            ).status_code == 422
        assert (await client.post(path, json=CONFIRM)).status_code == 403
        assert (
            await client.post(
                path, headers={**CSRF, "Origin": "https://wrong.test"}, json=CONFIRM
            )
        ).status_code == 403
        backend.session_exists.return_value = False
        assert (await client.post(path, headers=CSRF, json=CONFIRM)).status_code == 401
        client.cookies.clear()
        assert (await client.post(path, json=CONFIRM)).status_code == 401
        denied = await client.post(
            path, headers={"Authorization": "invalid"}, json=CONFIRM
        )
        assert denied.status_code == 401
        async with sessions() as db:
            assert await db.get(DocumentChunk, 91)

        # Header authorization works without a dashboard cookie or session store.
        backend.session_exists.reset_mock()
        accepted = await client.post(
            path, headers={"Authorization": "test-only"}, json=CONFIRM
        )
        assert accepted.status_code == 200 and accepted.json()["chunks"] == 5
        backend.session_exists.assert_not_awaited()

    run(verify())


@pytest.mark.parametrize("status", [Status.QUEUED, Status.RUNNING])
def test_busy_reset(indexed: Dashboard, status: Status) -> None:
    run, sessions, client, _ = indexed

    async def verify() -> None:
        async with sessions.begin() as db:
            db.add(article_job(status))
        pages = [
            await read_page(client, screen) for screen in (JOBS, "/diagnostics/actions")
        ]
        for path in (CHUNKS, CLEANED):
            assert all(not page.select(f'form[hx-post="{path}"]') for page in pages)
            assert (
                await client.post(path, headers=CSRF, json=CONFIRM)
            ).status_code == 409
        async with sessions() as db:
            assert await db.get(DocumentChunk, 91)

    run(verify())


@pytest.mark.parametrize("path", [CHUNKS, CLEANED])
def test_reset_rollback_and_lock(
    indexed: Dashboard, path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, sessions, client, _ = indexed
    retire = generations._retire_index_rows

    async def verify() -> None:
        async def fail_after_deletes(session, *, article_id):
            assert await retire(session, article_id=article_id) == (5, 5)
            async with sessions.begin() as competitor:
                # The same PostgreSQL inventory key used by job admission.
                lock = select(func.pg_try_advisory_xact_lock(51001, 1))
                assert (await competitor.exec(lock)).one() is False
            raise RuntimeError("simulated rollback")

        monkeypatch.setattr(generations, "_retire_index_rows", fail_after_deletes)
        with pytest.raises(RuntimeError, match="simulated rollback"):
            await client.post(path, headers=CSRF, json=CONFIRM)
        async with sessions.begin() as db:
            await require_idle_inventory(db)
            article = await db.get(Article, 1)
            assert (
                article
                and article.active_generation_id == 73
                and article.cleaned_html == "CLEANED_HTML"
            )
            assert await db.get(DocumentChunk, 91)
            assert len((await db.exec(select(ChunkEmbedding))).all()) == 7
            restored = await db.get(DocumentGeneration, 73)
            assert restored and restored.status == Build.COMPLETE

    run(verify())


@pytest.mark.parametrize("path", [CHUNKS, CLEANED])
def test_manual_rebuild_after_reset(
    dashboard: Dashboard, vector_run, path: str
) -> None:
    run, sessions, client, _ = dashboard
    # Keep the ASGI transport for management while vector_run intercepts IOQS HTTP.
    send = client.send

    async def embed(texts: list[str]) -> list[EmbeddingResult]:
        return [EmbeddingResult(i, [1.0] * 3072) for i in range(len(texts))]

    async def verify() -> None:
        initial = await vector_run(sessions, embed, IngestionMode.FULL)
        assert initial.inserted == 4 and initial.failed == 0
        async with sessions() as db:
            old = set((await db.exec(select(Article.active_generation_id))).all())
            assert len(old) == 4 and None not in old

        request = client.build_request("POST", path, headers=CSRF, json=CONFIRM)
        assert (await send(request)).status_code == 200
        if path == CLEANED:
            prepared = await vector_run(sessions, embed, IngestionMode.PREPARE_ONLY)
            assert prepared.unchanged == 4 and prepared.failed == 0
        async with sessions() as db:
            assert all(
                a.indexing_status == State.CLEANED and a.cleaned_html
                for a in (await db.exec(select(Article))).all()
            )
            assert not (await db.exec(select(DocumentChunk))).all()

        built = await vector_run(sessions, embed, IngestionMode.CHUNK_ONLY)
        assert built.unchanged == 4 and built.failed == 0
        async with sessions() as db:
            assert not (await db.exec(select(ChunkEmbedding))).all()
        await vector_run(sessions, embed, IngestionMode.EMBED_ONLY)
        async with sessions() as db:
            articles = (await db.exec(select(Article))).all()
            assert len(articles) == 4
            assert all(
                a.indexing_status == State.INDEXED
                and a.active_generation_id
                and a.active_generation_id not in old
                for a in articles
            )
            history = (await db.exec(select(DocumentGeneration))).all()
            assert len(history) == 8
            assert all(
                g.status == (Build.RETIRED if g.id in old else Build.COMPLETE)
                for g in history
            )

    run(verify())


@pytest.mark.parametrize("path", [CHUNKS, CLEANED])
def test_article_reset_during_foreign_job(indexed: Dashboard, path: str) -> None:
    run, sessions, client, _ = indexed

    async def verify() -> None:
        async with sessions.begin() as db:
            job = article_job(Status.RUNNING)
            job.source_type = SourceType.TAG
            db.add(job)
        assert (await client.post(path, headers=CSRF, json=CONFIRM)).status_code == 200
        async with sessions() as db:
            saved = await db.get(IngestionJob, 42)
            assert saved and saved.status == Status.RUNNING
            assert await db.get(DocumentChunk, 91) is None
            assert await db.get(DocumentChunk, 94) is not None

    run(verify())
