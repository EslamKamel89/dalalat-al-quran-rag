from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import BigInteger, cast, func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import Article


@dataclass(frozen=True, slots=True)
class ArticleSnapshot:
    article_id: int
    title: str
    last_ingestion_time: datetime
    deleted_at: datetime | None

    @property
    def source_id(self) -> int:
        return self.article_id


async def get_article_inventory(
    session: AsyncSession,
) -> dict[int, ArticleSnapshot]:
    statement = select(
        col(Article.upstream_id),
        col(Article.id),
        col(Article.name),
        col(Article.last_ingestion_time),
        col(Article.deleted_at),
    )  # type: ignore

    rows = (await session.exec(statement)).all()

    inventory: dict[int, ArticleSnapshot] = {}

    for upstream_id, article_id, title, ingestion_time, deleted_at in rows:
        if article_id is None:
            raise RuntimeError("Persisted article has no local ID")

        inventory[upstream_id] = ArticleSnapshot(
            article_id=article_id,
            title=title,
            last_ingestion_time=ingestion_time,
            deleted_at=deleted_at,
        )

    return inventory


async def get_article_by_upstream_id(
    session: AsyncSession, upstream_id: int
) -> Article | None:
    stmt = select(Article).where(col(Article.upstream_id) == upstream_id)
    return (await session.exec(stmt)).one_or_none()


async def lock_article_identity(
    session: AsyncSession,
    upstream_id: int,
) -> None:
    # SELECT pg_advisory_xact_lock(:upstream_id);
    statement = select(func.pg_advisory_xact_lock(cast(upstream_id, BigInteger)))

    await session.exec(statement)


async def get_article_for_update(
    session: AsyncSession,
    upstream_id: int,
) -> Article | None:
    statement = (
        select(Article)
        .where(col(Article.upstream_id) == upstream_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    return (await session.exec(statement)).one_or_none()
