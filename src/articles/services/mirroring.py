"""Apply one IOQS page and commit its observations and checkpoint together."""

from datetime import UTC, datetime
from time import perf_counter

from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import Article, ArticleIndexingStatus, SourceType
from src.articles.repositories.articles import (
    ArticleSnapshot,
    get_article_for_update,
    lock_article_identity,
)
from src.articles.repositories.generations import retire_article_chunks
from src.articles.schemas.ioqs import IOQSArticle, IOQSArticlePage
from src.articles.services.lifecycle import MirrorAction, classify_article
from src.articles.services.scan_reports import ArticleScanItem
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import IngestionJobItem, IngestionPhase
from src.ingestion.repositories.jobs import get_article_job
from src.ingestion.services.job_lifecycle import is_phase_active


class ArticleSnapshotConflict(Exception):
    """The local article changed after the scan snapshot was taken."""


class ArticleWriteError(Exception):
    """Carry only the failed observation across a page rollback."""

    def __init__(self, incoming: IOQSArticle, snapshot: ArticleSnapshot | None):
        super().__init__(f"Could not mirror article {incoming.id}")
        self.item = ArticleScanItem(
            article_id=snapshot.article_id if snapshot else None,
            upstream_id=incoming.id,
            title=incoming.name,
            action=None,
            failed=True,
        )


async def mirror_page(
    session_factory: SessionFactory,
    *,
    job_id: int,
    page: IOQSArticlePage,
    inventory: dict[int, ArticleSnapshot],
) -> None:
    started_at = perf_counter()
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)

        # Job 42 already committed page 1 and now expects page 2.
        # Replaying page 1 must leave the original observation untouched.
        if page.current_page < job.next_page:
            return

        # A delayed page 2 cannot modify job 42 after synchronization
        # has finished and job.phase has advanced to PREPARE.
        if (
            not is_phase_active(job, IngestionPhase.SYNCHRONIZE)
            or page.current_page != job.next_page
        ):
            raise ValueError("Unexpected page or inactive scan")
        if page.per_page != job.page_size or job.expected_total not in (
            None,
            page.total,
        ):
            raise ValueError("Inventory bounds changed")
        job.expected_total = page.total
        await session.flush()

        for incoming in sorted(page.data, key=lambda article: article.id):
            snapshot = inventory.get(incoming.id)
            try:
                item = await mirror_article(session, incoming, snapshot)
                session.add(
                    IngestionJobItem(
                        job_id=job_id,
                        source_type=SourceType.ARTICLE,
                        upstream_id=item.upstream_id,
                        source_id=item.article_id,
                        title=item.title,
                        action=item.action,
                    )
                )
                # Attribute immediate constraint failures to this observation.
                await session.flush()
            except Exception as exc:
                raise ArticleWriteError(incoming, snapshot) from exc

        job.next_page += 1

    pr(
        {
            "status": "success",
            "job_id": job_id,
            "page": page.current_page,
            "committed_articles": len(page.data),
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        "ArticleMirror.mirror_page.persist",
    )


async def mirror_article(
    session: AsyncSession,
    incoming: IOQSArticle,
    snapshot: ArticleSnapshot | None,
) -> ArticleScanItem:
    await lock_article_identity(session, incoming.id)
    article = await get_article_for_update(session, incoming.id)
    validate_article_snapshot(article, snapshot)
    action = classify_article(article, incoming)

    if article is None:
        article = Article(
            upstream_id=incoming.id,
            name=incoming.name,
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
    return ArticleScanItem(article.id, incoming.id, incoming.name, action)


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


def apply_article_fields(article: Article, incoming: IOQSArticle) -> None:
    article.name = incoming.name
    article.description = incoming.description
    article.created_at = incoming.created_at
    article.updated_at = incoming.updated_at
    article.deleted_at = incoming.deleted_at
    article.seq = incoming.seq
    article.series = incoming.series
    article.parent = incoming.parent
    article.enabled = incoming.enabled
