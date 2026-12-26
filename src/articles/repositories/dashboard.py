"""Read dashboard metadata and load article bodies only on request."""

from typing import cast

import sqlalchemy as sa
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import Select

from src.articles.schemas.dashboard import (
    ArticleDetail,
    ArticleFilters,
    ArticlePage,
    ArticleRow,
    ArticleTotals,
    HistoryPage,
)
from src.articles.models.storage import (
    Article,
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
    SourceType,
)
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem
from src.embeddings.models.embeddings import ChunkEmbedding

PAGE_SIZE = 20
Projection = Select[*tuple[object, ...]]


async def read_mappings(
    session: AsyncSession,
    statement: Projection,
) -> sa.engine.MappingResult:
    # SQLModel types multi-column exec as TupleResult. Its runtime Result also
    # exposes named projections, e.g. row["chunks"] for the count labelled chunks.
    result = await session.exec(statement)
    return cast(sa.engine.Result[tuple[object, ...]], result).mappings()


async def read_article_page(
    session: AsyncSession, page: int, filters: ArticleFilters
) -> ArticlePage:
    # Two vectors for chunk 73 count as two embeddings but only one chunk.
    # A tag with source_id=42 must never contribute to article 42.
    counts = (
        select(
            DocumentChunk.source_id,
            func.count(col(DocumentChunk.id).distinct()).label("chunks"),
            func.count(col(ChunkEmbedding.chunk_id)).label("vectors"),
        )
        .join(
            DocumentGeneration,
            col(DocumentGeneration.id) == DocumentChunk.generation_id,
        )
        .outerjoin(ChunkEmbedding, col(ChunkEmbedding.chunk_id) == DocumentChunk.id)
        .where(
            col(DocumentChunk.source_type) == SourceType.ARTICLE,
            col(DocumentGeneration.source_type) == SourceType.ARTICLE,
            col(DocumentGeneration.source_id) == DocumentChunk.source_id,
        )
        .group_by(col(DocumentChunk.source_id))
        .subquery()
    )
    criteria = []
    if search := filters.get("q"):
        # "42" can match a title, local ID 42 or upstream ID 42. Treat % and _ literally.
        match = col(Article.name).icontains(search, autoescape=True)
        if search.isdecimal() and len(search) <= 19 and int(search) <= 2**63 - 1:
            match = (
                match
                | (col(Article.id) == int(search))
                | (col(Article.upstream_id) == int(search))
            )
        criteria.append(match)
    if "status" in filters:
        criteria.append(
            col(Article.indexing_status) == ArticleIndexingStatus(filters["status"])
        )
    for value, field in (
        (filters.get("deleted"), col(Article.deleted_at)),
        (filters.get("active"), col(Article.active_generation_id)),
    ):
        if value is not None:
            criteria.append(field.is_not(None) if value == "yes" else field.is_(None))

    # One row per article, including those with no generations yet.
    articles = (
        sa.select(
            col(Article.id),
            col(Article.upstream_id),
            col(Article.name),
            col(Article.indexing_status),
            col(Article.deleted_at),
            col(Article.last_ingestion_time),
            func.coalesce(counts.c.chunks, 0).label("chunks"),
            func.coalesce(counts.c.vectors, 0).label("vectors"),
        )
        .outerjoin(counts, counts.c.source_id == col(Article.id))
        .where(*criteria)
        .subquery()
    )
    fields = articles.c
    summary = Projection(
        func.count().label("total"),
        func.coalesce(func.sum(fields.chunks), 0).label("chunks"),
        func.coalesce(func.sum(fields.vectors), 0).label("vectors"),
        func.count(fields.deleted_at).label("deleted"),
        *(
            func.count().filter(fields.indexing_status == status).label(status.value)
            for status in ArticleIndexingStatus
        ),
    ).select_from(articles)
    totals = cast(ArticleTotals, dict((await read_mappings(session, summary)).one()))
    pages = (totals["total"] + PAGE_SIZE - 1) // PAGE_SIZE
    page = min(page, max(1, pages))
    offset = (page - 1) * PAGE_SIZE
    query = (
        Projection(*articles.c)
        .order_by(fields.id.desc())
        .offset(offset)
        .limit(PAGE_SIZE)
    )
    rows: list[ArticleRow] = []
    if totals["total"]:
        rows = [
            cast(ArticleRow, dict(row)) for row in (await read_mappings(session, query))
        ]
    return {
        "totals": totals,
        "rows": rows,
        "page": page,
        "pages": pages,
        "first": offset + 1,
        "last": offset + len(rows),
        "numbers": range(max(1, page - 2), min(pages, page + 2) + 1),
    }


async def read_article_detail(
    session: AsyncSession, article_id: int, tab: str
) -> ArticleDetail | None:
    # /42 means Article.id=42 even when another article has upstream_id=42.
    if article_id > 2**63 - 1:
        return None
    fields: list[sa.SQLColumnExpression[object]] = [
        col(Article.id),
        col(Article.upstream_id),
        col(Article.name),
        col(Article.enabled),
        col(Article.indexing_status),
        col(Article.active_generation_id),
        col(Article.seq),
        col(Article.series),
        col(Article.parent),
        col(Article.created_at),
        col(Article.updated_at),
        col(Article.deleted_at),
        col(Article.last_ingestion_time),
    ]
    # For original alone, PostgreSQL returns the cleaned length without its body.
    if tab in {"original", "cleaned", "comparison"}:
        original, cleaned = col(Article.description), col(Article.cleaned_html)
        fields.extend(
            [
                sa.sql.functions.Function(
                    "char_length", original, type_=sa.Integer
                ).label("original_length"),
                sa.sql.functions.Function(
                    "char_length", cleaned, type_=sa.Integer
                ).label("cleaned_length"),
            ]
        )
    if tab in {"original", "comparison"}:
        fields.append(col(Article.description).label("original"))
    if tab in {"cleaned", "comparison", "passages"}:
        fields.append(col(Article.cleaned_html).label("cleaned"))
    query = Projection(*fields).where(col(Article.id) == article_id)
    row = (await read_mappings(session, query)).one_or_none()
    return cast(ArticleDetail, dict(row)) if row is not None else None


async def read_article_history(
    session: AsyncSession,
    article_id: int,
    upstream_id: int,
    part: int,
) -> HistoryPage | None:
    # IOQS 100 was recreated as article 42. Exclude article 17 and failed
    # insertions with no local ID, even if they also recorded IOQS 100.
    if part > (2**63 - 1) // PAGE_SIZE:
        return None
    job, item = IngestionJob, IngestionJobItem
    query = (
        select(job, item)
        .join(item, col(item.job_id) == job.id)
        .where(
            col(job.source_type) == SourceType.ARTICLE,
            col(item.source_type) == SourceType.ARTICLE,
            col(item.source_id) == article_id,
            col(item.upstream_id) == upstream_id,
        )
        .order_by(col(job.created_at).desc(), col(job.id).desc())
        .offset((part - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE + 1)
    )
    rows = (await session.exec(query)).all()
    if not rows and part > 1:
        return None
    return {"rows": rows[:PAGE_SIZE], "part": part, "more": len(rows) > PAGE_SIZE}
