from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import Article, DocumentChunk, DocumentGeneration


async def get_article_by_upstream_id(
    session: AsyncSession, upstream_id: int
) -> Article | None:
    stmt = select(Article).where(col(Article.upstream_id) == upstream_id)
    return (await session.exec(stmt)).one_or_none()


async def get_generation_chunks(
    session: AsyncSession, generation_id: int
) -> list[DocumentChunk]:
    stmt = (
        select(DocumentChunk)
        .join(
            DocumentGeneration,
            col(DocumentGeneration.id) == col(DocumentChunk.generation_id),
        )
        .where(
            col(DocumentGeneration.id) == generation_id,
            col(DocumentChunk.source_id) == col(DocumentGeneration.source_id),
            col(DocumentChunk.source_type) == col(DocumentGeneration.source_type),
        )
        .order_by(col(DocumentChunk.chunk_index))
    )
    return list((await session.exec(stmt)).all())
