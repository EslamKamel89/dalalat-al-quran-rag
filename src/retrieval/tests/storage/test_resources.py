"""Exercise independent rankings without exposing another public resource."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

import pytest
from sqlmodel import select

from src.articles.models.storage import SourceType
from src.core.config.settings import Settings
from src.embeddings.clients.embeddings import EmbeddingAdapter, EmbeddingResult
from src.ingestion.tests.storage.database import (  # noqa: F401
    database,
    postgres_settings,
)
from src.retrieval.models.history import RetrievalRecord
from src.retrieval.repositories.candidates import Candidate
from src.retrieval.services.context import retrieve_resources
from src.retrieval.services.search import article_search
from src.retrieval.services.selection import SelectionLimits


if TYPE_CHECKING:
    from src.ingestion.tests.storage.test_resource_scans import Database


@pytest.mark.parametrize("tag_state", ["success", "empty", "failed", "foreign"])
def test_resource_outcomes(
    database: Database,
    postgres_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tag_state: str,
) -> None:
    run, sessions = database
    settings = postgres_settings.model_copy(update={"public_origin": "https://test"})
    vector = [1.0] + [0.0] * 3071
    provider = AsyncMock(return_value=[EmbeddingResult(0, vector)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)
    # Both resources own local ID 17. Tag 17 has room for one passage, article 17 for two.
    row = Candidate(
        source_type=SourceType.ARTICLE,
        source_id=17,
        upstream_id=64,
        title="النور",
        generation_id=73,
        chunk_id=91,
        chunk_index=0,
        chunk_text="نور",
        section=None,
        start_offset=None,
        end_offset=None,
        token_count=4,
        distance=0.25,
    )
    article_rows = [row, replace(row, chunk_id=92, chunk_index=1, chunk_text="الحق")]
    article_lookup = AsyncMock(return_value=article_rows)
    tag_rows = [
        replace(
            item,
            source_type=SourceType.TAG,
            chunk_id=item.chunk_id + 10,
            metadata={"topic": 42},
        )
        for item in article_rows
    ]
    tag_lookup = AsyncMock(return_value=tag_rows)
    if tag_state == "empty":
        tag_lookup.return_value = []
    elif tag_state == "failed":
        tag_lookup.side_effect = RuntimeError("private detail")
    elif tag_state == "foreign":
        tag_lookup.return_value = article_rows
    articles = replace(
        article_search(settings),
        find_candidates=article_lookup,
        candidate_limit=3,
        selection=SelectionLimits(2, 2, 8, 0),
    )
    tags = replace(
        articles,
        source_type=SourceType.TAG,
        find_candidates=tag_lookup,
        candidate_limit=2,
        selection=SelectionLimits(1, 1, 4, 0),
        chunk_url=lambda item: f"https://test/tags/{item.chunk_id}",
    )

    async def verify() -> None:
        results = await retrieve_resources(
            "  نور  ",
            resources=[tags, articles],
            channel="public",
            settings=settings,
            sessions=sessions,
        )
        provider.assert_awaited_once_with(["نور"])
        (tag_call,) = tag_lookup.await_args_list
        (article_call,) = article_lookup.await_args_list
        article_db, model, article_vector, article_limit = article_call.args
        tag_db, tag_model, tag_vector, tag_limit = tag_call.args
        assert article_db is not tag_db
        assert tag_model == model and tag_vector == article_vector == vector
        assert (tag_limit, article_limit) == (2, 3)
        article_results = results[SourceType.ARTICLE]
        assert article_results is not None
        assert (
            article_results[0].chunk_url
            == "https://test/articles/64/generations/73/chunks/91"
        )
        assert [(item.rank, item.chunk_id) for item in article_results] == [
            (1, 91),
            (2, 92),
        ]
        saved_matches = [
            {"source_type": "article", "chunk_id": i, "score": row.cosine_similarity}
            for i in (91, 92)
        ]
        tag_results = results[SourceType.TAG]
        if tag_state == "success":
            assert tag_results is not None and len(tag_results) == 1
            assert tag_results[0].rank == 1 and tag_results[0].metadata == {"topic": 42}
            assert tag_results[0].chunk_url == "https://test/tags/101"
            saved_matches.insert(
                0,
                {"source_type": "tag", "chunk_id": 101, "score": row.cosine_similarity},
            )
        elif tag_state == "empty":
            assert tag_results == []
        else:
            assert tag_results is None
        async with sessions() as db:
            saved = (await db.exec(select(RetrievalRecord))).one()
            assert saved.question == "  نور  " and saved.outcome == "success"
            assert saved.matches == saved_matches
            assert saved.resource_outcomes == {
                "article": "success",
                "tag": "failed" if tag_state == "foreign" else tag_state,
            }

    run(verify())


def test_shared_embedding_failure(
    database: Database, postgres_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, sessions = database
    provider = AsyncMock(side_effect=TimeoutError("private provider details"))
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)
    lookup = AsyncMock()
    articles = replace(article_search(postgres_settings), find_candidates=lookup)
    tags = replace(articles, source_type=SourceType.TAG)

    async def verify() -> None:
        results = await retrieve_resources(
            "نور",
            resources=[articles, tags],
            channel="mcp",
            settings=postgres_settings,
            sessions=sessions,
        )
        provider.assert_awaited_once_with(["نور"])
        lookup.assert_not_awaited()
        assert results == {SourceType.ARTICLE: None, SourceType.TAG: None}
        async with sessions() as db:
            saved = (await db.exec(select(RetrievalRecord))).one()
            assert saved.outcome == "failed" and saved.matches == []
            assert saved.resource_outcomes == {"article": "failed", "tag": "failed"}

    run(verify())


@pytest.mark.parametrize("fails", [False, True])
def test_no_hits_distinguishes_failed_lookup_from_empty(
    database: Database,
    postgres_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    fails: bool,
) -> None:
    run, sessions = database
    provider = AsyncMock(return_value=[EmbeddingResult(0, [1.0] + [0.0] * 3071)])
    monkeypatch.setattr(EmbeddingAdapter, "embed_batch", provider)
    articles = article_search(postgres_settings)
    lookup = AsyncMock(return_value=[])
    if fails:
        lookup.side_effect = TimeoutError()
    tags = replace(articles, source_type=SourceType.TAG, find_candidates=lookup)

    async def verify() -> None:
        results = await retrieve_resources(
            "نور",
            resources=[articles, tags],
            channel="public",
            settings=postgres_settings,
            sessions=sessions,
        )
        assert results[SourceType.ARTICLE] == []
        assert results[SourceType.TAG] == (None if fails else [])
        async with sessions() as db:
            saved = (await db.exec(select(RetrievalRecord))).one()
            expected = "failed" if fails else "empty"
            assert saved.matches == [] and saved.outcome == expected
            assert saved.resource_outcomes == {"article": "empty", "tag": expected}

    run(verify())
