from dataclasses import dataclass

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import Article, ArticleIndexingStatus, SourceType
from src.articles.repositories.articles import ArticleSnapshot
from src.ingestion.models.jobs import IngestionJobItem


@dataclass(frozen=True, slots=True)
class IndexingCandidate:
    upstream_id: int
    snapshot: ArticleSnapshot


async def get_indexing_candidates(
    session: AsyncSession,
    *,
    job_id: int,
    after_article_id: int | None,
    limit: int,
    milestone: ArticleIndexingStatus = ArticleIndexingStatus.PENDING,
) -> list[IndexingCandidate]:
    """Fetch a bounded batch of live observations for preparation or chunking.

    SELECT
        a.id,
        a.upstream_id,
        a.name,
        a.last_ingestion_time
    FROM articles AS a
    INNER JOIN ingestion_job_items AS i
        ON i.source_id = a.id
    WHERE i.job_id = :job_id
    AND i.source_type = 'article'
    AND i.upstream_id = a.upstream_id
    AND i.action IS NOT NULL
    AND i.is_missing IS FALSE
    AND a.deleted_at IS NULL
    AND a.indexing_status = :milestone
    AND a.id > :after_article_id  -- omitted for the first batch
    ORDER BY a.id ASC
    LIMIT :limit;
    """
    if milestone not in (ArticleIndexingStatus.PENDING, ArticleIndexingStatus.CLEANED):
        raise ValueError("Expected a preparation or chunking milestone")
    statement = (
        select(
            col(Article.id),
            col(Article.upstream_id),
            col(Article.name),
            col(Article.last_ingestion_time),
        )
        .join(
            IngestionJobItem,
            col(IngestionJobItem.source_id) == col(Article.id),
        )
        .where(
            col(IngestionJobItem.job_id) == job_id,
            col(IngestionJobItem.source_type) == SourceType.ARTICLE,
            col(IngestionJobItem.upstream_id) == col(Article.upstream_id),
            col(IngestionJobItem.action).is_not(None),
            col(IngestionJobItem.is_missing).is_(False),
            col(Article.deleted_at).is_(None),
            # Article 17 remains PENDING after a preparation failure
            # and is selected again. Article 18 is CLEANED and waits
            # for the separate chunking phase.
            col(Article.indexing_status) == milestone,
        )
    )
    # after_article_id is None when fetching the first batch, because we haven't processed any articles yet.
    if after_article_id is not None:
        statement = statement.where(col(Article.id) > after_article_id)
    statement = statement.order_by(col(Article.id).asc()).limit(limit)
    rows = (await session.exec(statement)).all()
    return [
        IndexingCandidate(
            upstream_id=upstream_id,
            snapshot=ArticleSnapshot(
                article_id=article_id,  # type: ignore
                title=title,
                last_ingestion_time=last_ingestion_time,
                deleted_at=None,
            ),
        )
        for article_id, upstream_id, title, last_ingestion_time in rows
    ]
