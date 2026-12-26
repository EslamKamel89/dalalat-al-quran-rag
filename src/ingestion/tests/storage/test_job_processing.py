"""Current articles and retained builds must match the saved job identities."""

from src.articles.models.storage import (
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.services.lifecycle import MirrorAction
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.articles.tests.dashboard.test_article_indexing import indexed  # noqa: F401
from src.ingestion.models.jobs import (
    IngestionJobItem,
    IngestionJobStatus as Status,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.dashboard_detail import read_job_detail
from src.ingestion.tests.storage.dashboard_examples import (
    JOBS,
    STAMP,
    Dashboard,
    article_job,
    element,
    read_page,
)
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.embeddings.models.embeddings import ChunkEmbedding


def test_model_scope_and_article_identity(indexed: Dashboard) -> None:
    run, sessions, client, _ = indexed

    async def verify() -> None:
        async with sessions.begin() as db:
            for key, pin in [(42, 801), (43, None), (44, 802)]:
                job = article_job(Status.COMPLETED, key)
                job.embedding_model_id = pin
                job.phase = IngestionPhase.EMBED
                db.add(job)
            # Model 801 has a failed generation with a chunk embedded only under 802.
            db.add(
                DocumentGeneration(
                    id=78,
                    source_id=1,
                    source_type=SourceType.ARTICLE,
                    status=DocumentGenerationStatus.FAILED,
                    embedding_model_id=801,
                    created_at=STAMP,
                    expected_chunk_count=4,
                    persisted_chunk_count=1,
                )
            )
            await db.flush()
            for key in (42, 43, 44):
                # Only local 1 / upstream 100 still matches. Each other row matches one ID.
                for local, upstream in [(1, 100), (2, 777), (999, 102)]:
                    db.add(
                        IngestionJobItem(
                            job_id=key,
                            source_id=local,
                            upstream_id=upstream,
                            title="historical",
                            source_type=SourceType.ARTICLE,
                            action=MirrorAction.INSERT,
                        )
                    )
            db.add(
                DocumentChunk(
                    id=78,
                    generation_id=78,
                    source_type=SourceType.ARTICLE,
                    source_id=1,
                    chunk_index=0,
                    content="PRIVATE_CHUNK",
                    token_count=None,
                )
            )
            await db.flush()
            db.add(
                ChunkEmbedding(chunk_id=78, embedding_model_id=802, embedding=[0, 1, 0])
            )

        async with sessions() as db:
            detail = await read_job_detail(db, 42)
            assert detail and detail.model and detail.model.id == 801
            data = detail.processing
            assert data and (
                data.matched,
                data.cleaned,
                data.active,
                data.inactive,
            ) == (1, 1, 1, 2)
            assert (data.expected, data.persisted, data.chunks, data.vectors) == (
                6,
                3,
                3,
                2,
            )
            assert (data.tokens, data.measured) == (912, 2)
            unpinned = await read_job_detail(db, 43)
            assert unpinned and unpinned.processing
            assert (
                unpinned.processing.chunks == 4 and unpinned.processing.vectors is None
            )
            other = await read_job_detail(db, 44)
            assert (
                other
                and other.processing
                and other.processing.chunks == other.processing.vectors == 0
            )

        page = await read_page(client, JOBS + "/42")
        assert "PRIVATE_" not in str(page) and "CLEANED_HTML" not in str(page)
        panel = element(page, "#processing-data")
        assert [heading.text for heading in panel.select("h3")] == [
            "Indexing status",
            "Retained generations",
            "Chunks",
        ]
        assert [
            row.get_text(strip=True) for row in panel.select("dl")[2].select("div")
        ] == [
            "Expected6",
            "Persisted3",
            "Actual3",
        ]
        assert element(panel, "progress")["value"] == "2"
        assert element(panel, "progress")["max"] == "3"
        assert (
            element(page, "#passages-1")["href"]
            == "/diagnostics/articles/1?tab=passages"
        )
        assert (
            element(page, "#generations-1")["href"]
            == "/diagnostics/articles/1?tab=generations"
        )
        assert "2 of 3 with vectors" in panel.text and "66.67%" in panel.text
        assert "912 stored tokens across 2 of 3" in panel.text
        links = page.select("#item-results li a")
        assert len(links) == 1 and links[0]["href"] == "/diagnostics/articles/1"
        assert "No current match" in element(page, "#item-results").text

    run(verify())


def test_unreliable_totals_and_local_embedding(dashboard: Dashboard) -> None:
    run, sessions, client, _ = dashboard

    async def verify() -> None:
        async with sessions.begin() as db:
            for key, expected in [(1, None), (2, 0), (3, 2), (4, 1)]:
                job = article_job(Status.FAILED, key)
                job.expected_total = expected
                job.inventory_complete = key == 3
                if key == 4:
                    job.mode = IngestionMode.EMBED_ONLY
                    job.phase = IngestionPhase.EMBED
                db.add(job)
            await db.flush()
            db.add(
                IngestionJobItem(
                    job_id=3,
                    source_type=SourceType.ARTICLE,
                    upstream_id=10,
                    title="failed",
                    failed=True,
                )
            )
        for key in (1, 2, 3, 4):
            page = await read_page(client, f"{JOBS}/{key}")
            inventory = element(page, '[aria-labelledby="inventory"]')
            assert not inventory.select("progress")
            assert not page.select("#processing-data dl, #processing-links a")
            assert (
                "Not applicable" if key == 4 else "Coverage unknown"
            ) in inventory.text
            assert f"Job #{key} failed" in element(page, "#item-summary").text

    run(verify())
