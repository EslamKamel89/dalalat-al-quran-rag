from datetime import UTC, datetime

from src.articles.models.storage import Article, ArticleIndexingStatus

URL = "/diagnostics/articles"


async def seed_articles(sessions, count):
    now = datetime.now(UTC)
    states = list(ArticleIndexingStatus)
    async with sessions.begin() as session:
        for i in range(count):
            session.add(
                Article(
                    id=i + 1,
                    upstream_id=100 + i,
                    name=f"مقال {i} " + "عنوان طويل " * 7,
                    description="PRIVATE_HTML",
                    cleaned_html="CLEANED_HTML",
                    enabled=(None, False, True)[i % 3],
                    deleted_at=now if i == 1 else None,
                    last_ingestion_time=now,
                    indexing_status=states[i % len(states)],
                )
            )
