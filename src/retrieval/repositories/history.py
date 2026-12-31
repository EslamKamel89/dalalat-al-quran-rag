"""Read saved rankings independently of the current article mirror."""

from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.retrieval.models.history import RetrievalRecord, SavedMatch


@dataclass(frozen=True, slots=True)
class HistoryPage:
    rows: Sequence[RetrievalRecord]
    page: int
    pages: int
    total: int


async def read_history(db: AsyncSession, page: int) -> HistoryPage:
    total = (await db.exec(select(func.count()).select_from(RetrievalRecord))).one()
    pages = max(1, (total + 19) // 20)
    page = min(page, pages)
    # Equal timestamps still put request 42 ahead of 41 across the page boundary.
    query = (
        select(RetrievalRecord)
        .order_by(
            col(RetrievalRecord.created_at).desc(),
            col(RetrievalRecord.id).desc(),
        )
        .offset((page - 1) * 20)
        .limit(20)
    )
    return HistoryPage((await db.exec(query)).all(), page, pages, total)


@dataclass(frozen=True, slots=True)
class Passage:
    title: str
    content: str


async def current_passages(
    db: AsyncSession, matches: list[SavedMatch]
) -> dict[int, Passage]:
    # Only article matches may be resolved against the article mirror.
    article_chunk_ids = [
        match["chunk_id"]
        for match in matches
        if match.get("source_type", SourceType.ARTICLE) == SourceType.ARTICLE
    ]
    if not article_chunk_ids:
        return {}
    # If 91 has disappeared, only 17 resolves. The template still renders both saved ranks.
    chunk, generation = DocumentChunk, DocumentGeneration
    query = (
        select(col(chunk.id), Article.name, chunk.content)
        .join(generation, col(generation.id) == chunk.generation_id)
        .join(Article, col(Article.id) == chunk.source_id)
        .where(
            col(chunk.id).in_(article_chunk_ids),
            col(chunk.source_type) == SourceType.ARTICLE,
            col(generation.source_type) == SourceType.ARTICLE,
            col(generation.source_id) == chunk.source_id,
            col(generation.status) == DocumentGenerationStatus.COMPLETE,
            col(Article.active_generation_id) == chunk.generation_id,
            col(Article.deleted_at).is_(None),
        )
    )
    return {
        key: Passage(title, content)
        for key, title, content in await db.exec(query)
        if key is not None
    }
