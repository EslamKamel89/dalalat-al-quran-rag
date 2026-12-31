"""Remove a missing article only if the original snapshot still matches."""

from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.repositories.articles import (
    ArticleSnapshot,
    get_article_for_update,
    lock_article_identity,
)
from src.articles.repositories.generations import retire_article_chunks
from src.articles.services.mirroring import (
    ArticleSnapshotConflict,
    validate_article_snapshot,
)


async def remove_missing_article(
    session: AsyncSession, upstream_id: int, snapshot: ArticleSnapshot
) -> None:
    # If article 817 changed since page 1, roll back the entire reconciliation.
    await lock_article_identity(session, upstream_id)
    article = await get_article_for_update(session, upstream_id)
    if article is None:
        raise ArticleSnapshotConflict("Article disappeared during the scan")
    validate_article_snapshot(article, snapshot)
    await retire_article_chunks(session, article)
    await session.delete(article)
