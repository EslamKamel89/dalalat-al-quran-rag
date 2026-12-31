"""One validated question, independently ranked resources and one history write."""

from typing import Literal

from src.articles.models.storage import SourceType
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.retrieval.models.history import Outcome, RetrievalRecord, SavedMatch
from src.retrieval.services.search import (
    InvalidQuestion,
    ResourceSearch,
    article_search,
    embed_question,
    search_resource,
)
from src.retrieval.services.selection import Evidence

Channel = Literal["api", "public", "mcp"]
type Results = dict[SourceType, list[Evidence] | None]


async def retrieve_articles(
    question: str,
    *,
    channel: Channel,
    settings: Settings,
    sessions: SessionFactory,
) -> list[Evidence]:
    # All three article callers use the same ranking, even though MCP omits diagnostics.
    results = await retrieve_resources(
        question,
        resources=[article_search(settings)],
        channel=channel,
        settings=settings,
        sessions=sessions,
    )
    articles = results[SourceType.ARTICLE]
    if articles is None:
        raise RuntimeError("Article retrieval unavailable")
    return articles


async def retrieve_resources(
    question: str,
    *,
    resources: list[ResourceSearch],
    channel: Channel,
    settings: Settings,
    sessions: SessionFactory,
) -> Results:
    # None means unavailable. A completed lookup with no matches returns [].
    results: Results = {resource.source_type: None for resource in resources}
    if not resources or len(results) != len(resources):
        raise ValueError("Expected distinct search resources")
    try:
        query = await embed_question(question, settings=settings, sessions=sessions)
    except InvalidQuestion:
        raise
    except Exception:
        # A provider failure affects every resource using this question vector.
        pr({"channel": channel, "status": "unavailable"}, "Retrieval.embed_question")
    else:
        for resource in resources:
            try:
                results[resource.source_type] = await search_resource(
                    query, resource, sessions
                )
            except Exception:
                # A failed tag lookup must not discard article matches or expose SQL.
                pr(
                    {"resource": resource.source_type.value, "status": "unavailable"},
                    "Retrieval.search_resource",
                )
    await record_history(sessions, channel, question, results)
    return results


async def record_history(
    sessions: SessionFactory,
    channel: Channel,
    question: str,
    results: Results,
) -> None:
    try:
        matches: list[SavedMatch] = []
        outcomes: dict[str, Outcome] = {}
        article_only = results.keys() == {SourceType.ARTICLE}
        for resource, rows in results.items():
            if rows is None:
                outcomes[resource.value] = "failed"
                continue
            outcomes[resource.value] = "success" if rows else "empty"
            # Rank 1 is the first match for its resource. Keep the original
            # article-only JSON and never store text, URLs or provider details.
            for row in rows:
                match = SavedMatch(chunk_id=row.chunk_id, score=row.score)
                if not article_only:
                    match["source_type"] = resource.value
                matches.append(match)

        # A successful article hit survives a failed tag lookup. With no hits,
        # only a fully completed search can be reported as empty.
        outcome: Outcome = "empty"
        if matches:
            outcome = "success"
        elif "failed" in outcomes.values():
            outcome = "failed"
        async with sessions.begin() as db:
            db.add(
                RetrievalRecord(
                    channel=channel,
                    question=question,
                    outcome=outcome,
                    matches=matches,
                    resource_outcomes=None if article_only else outcomes,
                )
            )
    except Exception:
        # Database exceptions can include the question in bound parameters.
        pr({"channel": channel, "status": "unavailable"}, "Retrieval.record_history")
