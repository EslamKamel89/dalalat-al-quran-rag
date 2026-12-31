"""Exercise the plain query and eligibility boundary without provider calls."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from src.articles.models.storage import (
    Article,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.tests.dashboard.conftest import dashboard  # noqa: F401
from src.articles.tests.dashboard.test_article_indexing import indexed  # noqa: F401
from src.core.config.settings import Settings
from src.embeddings.clients.embeddings import EmbeddingAdapter, EmbeddingResult
from src.embeddings.models.embeddings import ChunkEmbedding
from src.embeddings.repositories.embeddings import resolve_embedding_configuration
from src.ingestion.tests.storage.dashboard_examples import STAMP
from src.ingestion.tests.storage.database import (  # noqa: F401
    database,
    postgres_settings,
)
from src.retrieval.repositories.candidates import Candidate, cosine_similarity
from src.retrieval.services.search import (
    ResourceSearch,
    article_search,
    embed_question,
    search_candidates,
)
from src.retrieval.services.selection import SelectionLimits, select_passages


def test_cosine_similarity() -> None:
    assert cosine_similarity(0) == 1
    assert cosine_similarity(0.6) == pytest.approx(0.82)
    assert cosine_similarity(2) == -1


def test_search_candidates(indexed, postgres_settings, monkeypatch, tmp_path) -> None:
    run, sessions, _, _ = indexed
    question = "ما الفرق بين منه وفيه؟"
    vector = [1.0] + [0.0] * 3071
    provider = AsyncMock(return_value=[EmbeddingResult(0, vector)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)

    for key in (
        "TOP_N_CHUNKS",
        "PER_ARTICLE",
        "TOKEN_BUDGET",
        "MIN_SIMILARITY",
        "CANDIDATE_LIMIT",
    ):
        monkeypatch.delenv(f"APP_RETRIEVAL_{key}", raising=False)
    monkeypatch.setenv(
        "APP_ACTIVE_EMBEDDING_MODEL", postgres_settings.active_embedding_model
    )

    async def search(text=question, limit=1):
        settings = Settings.model_validate(
            {
                "_env_file": None,
                "retrieval_candidate_limit": limit,
                "retrieval_top_n_chunks": 1,
                "retrieval_per_article": 1,
            }
        )
        query = await embed_question(text, settings=settings, sessions=sessions)
        resource = article_search(settings)
        return resource, await search_candidates(query, resource, sessions)

    async def ranked_search(
        limits: SelectionLimits,
    ) -> tuple[ResourceSearch, list[Candidate]]:
        dotenv = tmp_path / ".env"
        dotenv.write_text(
            f"APP_RETRIEVAL_TOP_N_CHUNKS={limits.top_n_chunks}\n"
            f"APP_RETRIEVAL_PER_ARTICLE={limits.per_source}\n"
            f"APP_RETRIEVAL_TOKEN_BUDGET={limits.token_budget}\n"
            f"APP_RETRIEVAL_MIN_SIMILARITY={limits.min_similarity}\n"
            "APP_RETRIEVAL_CANDIDATE_LIMIT=3\n"
        )
        settings = Settings.model_validate({"_env_file": dotenv})
        resource = article_search(settings)
        query = await embed_question(question, settings=settings, sessions=sessions)
        candidates = await search_candidates(query, resource, sessions)
        return resource, select_passages(candidates, resource.selection)

    async def verify() -> None:
        # Simulate a malformed non-string caller at the validation boundary.
        with pytest.raises(ValueError):
            await search(None)  # pyright: ignore[reportArgumentType]
        for text, limit in (
            ("  ", 1),
            ("x" * 8193, 1),
            (question, True),
            (question, 0),
            (question, 101),
        ):
            with pytest.raises(ValueError):
                await search(text, limit)

        for limits in (
            SelectionLimits(True, 1, 456, 0),
            SelectionLimits(4, 1, 456, 0),
            SelectionLimits(2, 3, 456, 0),
            SelectionLimits(2, 1, 0, 0),
            SelectionLimits(2, 1, 456, float("nan")),
        ):
            with pytest.raises(ValueError):
                await ranked_search(limits)
        provider.assert_not_awaited()

        async with sessions.begin() as db:
            model = await resolve_embedding_configuration(
                db, selector=postgres_settings.active_embedding_model
            )
            build = await db.get(DocumentGeneration, 73)
            assert build
            build.embedding_model_id = model.id
            # 95 and 96 are closer but have the wrong resource or owner.
            # Existing three-dimensional vectors must never enter this distance calculation.
            for key in (90, 91, 95, 96):
                values = vector.copy()
                if key in (90, 91):
                    values[1] = 0.25
                db.add(
                    ChunkEmbedding(
                        chunk_id=key, embedding_model_id=model.id, embedding=values
                    )
                )

        config, rows = await search("  " + question + "  ")
        provider.assert_awaited_once_with([question])
        assert rows[0].cosine_similarity == pytest.approx(0.96875)
        assert config.source_type == SourceType.ARTICLE and config.version == "v1"
        assert [(r.chunk_id, r.distance) for r in rows] == [(90, 0.25)]
        assert (rows[0].source_id, rows[0].upstream_id, rows[0].generation_id) == (
            1,
            100,
            73,
        )
        _, tied = await search(limit=2)
        assert [row.chunk_id for row in tied] == [90, 91]

        # Both similarities display as 0.969, but chunk 91 is slightly closer.
        async with sessions.begin() as db:
            closer = await db.get(ChunkEmbedding, (91, model.id))
            assert closer
            closer.embedding = [1.0, 0.2499] + [0.0] * 3070
        config, ranked = await search("x" * 8192, limit=100)
        assert config.candidate_limit == 100
        assert [row.chunk_id for row in ranked] == [91, 90]
        assert [f"{row.cosine_similarity:.3f}" for row in ranked] == ["0.969", "0.969"]
        assert ranked[0].chunk_index == 0 and ranked[0].token_count == 456
        assert ranked[0].section == "الباب" and ranked[0].end_offset == len(
            ranked[0].chunk_text
        )
        _, first = await search()
        assert first == ranked[:1]

        # Both saved ranges start at zero. Keep the closer one, even with room for both.
        limits = SelectionLimits(2, 2, 912, 0.96)
        snapshot, distinct = await ranked_search(limits)
        assert snapshot.candidate_limit == 3
        assert snapshot.selection == limits and distinct == ranked[:1]

        # [0, 100) and [80, 120) overlap by half the shorter range.
        long = replace(ranked[0], start_offset=0, end_offset=100)
        short = replace(ranked[1], start_offset=80, end_offset=120, token_count=4)
        assert select_passages([long, short], limits) == [long]

        # Moving the start to 81 leaves less than half shared. Both fit in 460 tokens.
        pair = [long, replace(short, start_offset=81, end_offset=121)]
        assert select_passages(pair, replace(limits, token_budget=460)) == pair
        assert select_passages(pair, replace(limits, per_source=1)) == pair[:1]
        assert select_passages(pair, replace(limits, token_budget=4)) == pair[1:]
        assert select_passages(pair, replace(limits, token_budget=3)) == []
        assert select_passages(pair, replace(limits, min_similarity=0.97)) == []
        assert select_passages([replace(long, token_count=None)], limits) == []

        # Matching vectors alone cannot make a generation pinned to model 801 eligible.
        async with sessions.begin() as db:
            build = await db.get(DocumentGeneration, 73)
            assert build
            build.embedding_model_id = 801
        _, mismatched = await search()
        assert mismatched == []

        # Each case independently excludes generation 73.
        for active_id, deleted_at, status in (
            (72, None, DocumentGenerationStatus.COMPLETE),
            (73, STAMP, DocumentGenerationStatus.COMPLETE),
            (73, None, DocumentGenerationStatus.BUILDING),
        ):
            async with sessions.begin() as db:
                article = await db.get(Article, 1)
                build = await db.get(DocumentGeneration, 73)
                assert article and build
                article.active_generation_id = active_id
                article.deleted_at = deleted_at
                build.embedding_model_id = model.id
                build.status = status
            _, candidates = await search()
            assert candidates == []

        # A closer passage from article 2 wins globally even though its ID is higher.
        async with sessions.begin() as db:
            first_build = await db.get(DocumentGeneration, 73)
            second_build = await db.get(DocumentGeneration, 74)
            second = await db.get(Article, 2)
            assert first_build and second_build and second
            first_build.status = second_build.status = DocumentGenerationStatus.COMPLETE
            second_build.embedding_model_id = model.id
            second_build.expected_chunk_count = second_build.persisted_chunk_count = 1
            second_build.completed_at = STAMP
            second.deleted_at = None
            second.enabled = True
            second.active_generation_id = 74
            db.add(
                ChunkEmbedding(
                    chunk_id=93, embedding_model_id=model.id, embedding=vector
                )
            )
        _, mixed = await search(limit=2)
        assert [(row.source_id, row.chunk_id) for row in mixed] == [(2, 93), (1, 91)]

        _, selected = await ranked_search(SelectionLimits(2, 1, 912, 0.96))
        assert selected == mixed

        provider.return_value = [EmbeddingResult(0, [1.0])]
        with pytest.raises(ValueError, match="dimensions"):
            await search()
        provider.side_effect = TimeoutError
        with pytest.raises(TimeoutError):
            await search()

    run(verify())


def test_selection_boundaries() -> None:
    first = Candidate(
        source_type=SourceType.ARTICLE,
        source_id=1,
        upstream_id=64,
        title="النور",
        generation_id=73,
        chunk_id=90,
        chunk_index=0,
        chunk_text="نور",
        section=None,
        start_offset=None,
        end_offset=None,
        token_count=4,
        distance=1.0,
    )
    limits = SelectionLimits(
        top_n_chunks=2, per_source=2, token_budget=12, min_similarity=0.5
    )
    duplicate = replace(first, chunk_id=91, chunk_index=1)
    distinct = replace(first, chunk_id=92, chunk_index=2, chunk_text="الحق")
    # At exactly 0.5, missing offsets still permit distinct text from the same article.
    assert select_passages([first, duplicate, distinct], limits) == [first, distinct]
    below = replace(distinct, distance=1.00001)
    assert select_passages([below], limits) == []


def test_selection_global_limit() -> None:
    # Three different sources fit the budget. Keep the first two in database order.
    rows = [
        Candidate(
            source_type=SourceType.ARTICLE,
            source_id=i,
            upstream_id=60 + i,
            title=f"مقال {i}",
            generation_id=70 + i,
            chunk_id=90 + i,
            chunk_index=0,
            chunk_text="نور",
            section=None,
            start_offset=0,
            end_offset=3,
            token_count=4,
            distance=0.25,
        )
        for i in (1, 2, 3)
    ]
    limits = SelectionLimits(
        top_n_chunks=2, per_source=1, token_budget=12, min_similarity=0
    )
    assert select_passages(rows, limits) == rows[:2]
    assert select_passages([], limits) == []
