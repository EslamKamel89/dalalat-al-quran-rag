"""Apply article lifecycle decisions inside the shared page transaction."""

from datetime import UTC, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import Article, ArticleIndexingStatus
from src.articles.repositories.articles import (
    ArticleSnapshot,
    get_article_for_update,
    lock_article_identity,
)
from src.articles.repositories.generations import retire_article_chunks
from src.articles.services.handler import ArticleInput
from src.articles.services.lifecycle import MirrorAction, classify_article


class ArticleSnapshotConflict(Exception):
    """The local article changed after the scan snapshot was taken."""


async def mirror_article(
    session: AsyncSession,
    incoming: ArticleInput,
    snapshot: ArticleSnapshot | None,
) -> tuple[int, MirrorAction]:
    await lock_article_identity(session, incoming.upstream_id)
    article = await get_article_for_update(session, incoming.upstream_id)
    validate_article_snapshot(article, snapshot)
    action = classify_article(article, incoming)

    if article is None:
        article = Article(
            upstream_id=incoming.upstream_id,
            name=incoming.title,
            last_ingestion_time=datetime.now(UTC),
            indexing_status=(
                ArticleIndexingStatus.SKIPPED
                if incoming.deleted_at is not None
                else ArticleIndexingStatus.PENDING
            ),
        )
        apply_article_fields(article, incoming)
        session.add(article)
        await session.flush()
    elif action in (
        MirrorAction.UPDATE,
        MirrorAction.RESTORE,
        MirrorAction.SOFT_DELETE,
    ):
        await retire_article_chunks(session, article)
        if action == MirrorAction.SOFT_DELETE:
            if incoming.updated_at is not None and (
                article.updated_at is None or incoming.updated_at >= article.updated_at
            ):
                apply_article_fields(article, incoming)
            article.deleted_at = incoming.deleted_at
            article.indexing_status = ArticleIndexingStatus.SKIPPED
        else:
            apply_article_fields(article, incoming)
            article.indexing_status = ArticleIndexingStatus.PENDING
        article.last_ingestion_time = datetime.now(UTC)

    if article.id is None:
        raise RuntimeError("A mirrored article must have a persisted local ID")
    return article.id, action


def validate_article_snapshot(
    article: Article | None, snapshot: ArticleSnapshot | None
) -> None:
    if article is None and snapshot is None:
        return
    if (
        article is None
        or snapshot is None
        or article.id != snapshot.article_id
        or article.last_ingestion_time != snapshot.last_ingestion_time
        or article.deleted_at != snapshot.deleted_at
        or article.name != snapshot.title
    ):
        raise ArticleSnapshotConflict("Article changed after the scan started")


def apply_article_fields(article: Article, incoming: ArticleInput) -> None:
    article.name = incoming.title
    article.description = incoming.html
    article.created_at = incoming.created_at
    article.updated_at = incoming.updated_at
    article.deleted_at = incoming.deleted_at
    article.seq = incoming.metadata.seq
    article.series = incoming.metadata.series
    article.parent = incoming.metadata.parent
    article.enabled = incoming.metadata.enabled
