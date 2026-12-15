from asyncio import CancelledError
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter

import httpx
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.clients.ioqs import IOQSArticleClient
from src.articles.models.storage import Article, ArticleIndexingStatus, SourceType
from src.articles.repositories.storage import (
    ArticleSnapshot,
    get_article_for_update,
    get_article_inventory,
    lock_article_identity,
    retire_article_chunks,
)
from src.articles.schemas.ioqs import IOQSArticle, IOQSArticlePage
from src.articles.services.lifecycle import MirrorAction, classify_article
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem, IngestionJobStatus
from src.ingestion.repositories.jobs import (
    get_article_items,
    get_article_job,
    get_review_candidate,
    lock_article_inventory,
    require_idle_inventory,
)

SessionFactory = async_sessionmaker[AsyncSession]


class ArticleSnapshotConflict(Exception):
    """The local article changed after the scan snapshot was taken."""


@dataclass(frozen=True, slots=True)
class ArticleScanItem:
    article_id: int | None
    upstream_id: int
    title: str
    action: MirrorAction | None
    failed: bool = False


@dataclass(frozen=True, slots=True)
class MissingArticle:
    upstream_id: int
    title: str
    snapshot: ArticleSnapshot


@dataclass(frozen=True, slots=True)
class ArticleScanResult:
    job_id: int
    status: IngestionJobStatus
    pages: int
    items: tuple[ArticleScanItem, ...]
    missing: tuple[MissingArticle, ...]
    inventory_complete: bool

    def by_action(
        self,
    ) -> dict[MirrorAction, tuple[ArticleScanItem, ...]]:
        groups: dict[MirrorAction, list[ArticleScanItem]] = {
            action: [] for action in MirrorAction
        }

        for item in self.items:
            if item.action is not None:
                groups[item.action].append(item)

        return {action: tuple(items) for action, items in groups.items()}

    def count(self, action: MirrorAction) -> int:
        return sum(item.action == action for item in self.items)

    @property
    def observed(self) -> int:
        return len(self.items)

    @property
    def inserted(self) -> int:
        return self.count(MirrorAction.INSERT)

    @property
    def updated(self) -> int:
        return self.count(MirrorAction.UPDATE)

    @property
    def unchanged(self) -> int:
        return self.count(MirrorAction.UNCHANGED)

    @property
    def soft_deleted(self) -> int:
        return self.count(MirrorAction.SOFT_DELETE)

    @property
    def stale(self) -> int:
        return self.count(MirrorAction.STALE)

    @property
    def restored(self) -> int:
        return self.count(MirrorAction.RESTORE)

    @property
    def missing_count(self) -> int:
        return len(self.missing)

    @property
    def failed_items(self) -> tuple[ArticleScanItem, ...]:
        return tuple(item for item in self.items if item.failed)

    @property
    def failed(self) -> int:
        return len(self.failed_items)


def missing_snapshot(item: IngestionJobItem) -> ArticleSnapshot:
    if (
        not item.is_missing
        or item.source_id is None
        or item.snapshot_ingested_at is None
    ):
        raise ValueError("Incomplete missing article snapshot")
    return ArticleSnapshot(
        article_id=item.source_id,
        title=item.title,
        last_ingestion_time=item.snapshot_ingested_at,
        deleted_at=item.snapshot_deleted_at,
    )


async def get_article_scan_result(
    session_factory: SessionFactory, job_id: int
) -> ArticleScanResult:
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)
        rows = await get_article_items(session, job_id)
        return ArticleScanResult(
            job_id=job_id,
            status=job.status,
            pages=job.next_page - 1,
            inventory_complete=job.inventory_complete,
            items=tuple(
                ArticleScanItem(
                    article_id=row.source_id,
                    upstream_id=row.upstream_id,
                    title=row.title,
                    action=row.action,
                    failed=row.failed,
                )
                for row in rows
                if not row.is_missing
            ),
            missing=tuple(
                MissingArticle(row.upstream_id, row.title, missing_snapshot(row))
                for row in rows
                if row.is_missing
            ),
        )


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
        if page.current_page < job.next_page:
            return
        if (
            job.status != IngestionJobStatus.RUNNING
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


async def start_article_scan(session_factory: SessionFactory, page_size: int) -> int:
    async with session_factory.begin() as session:
        await require_idle_inventory(session)
        job = IngestionJob(
            source_type=SourceType.ARTICLE,
            status=IngestionJobStatus.QUEUED,
            page_size=page_size,
            created_at=datetime.now(UTC),
        )
        session.add(job)
        await session.flush()
        if job.id is None:
            raise RuntimeError("Missing ingestion job ID")
        job.status = IngestionJobStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.attempts = 1
        return job.id


async def _complete_article_scan(
    session_factory: SessionFactory,
    job_id: int,
    inventory: dict[int, ArticleSnapshot],
) -> None:
    """Publish missing candidates only after the validated iterator is exhausted."""
    async with session_factory.begin() as session:
        await lock_article_inventory(session)
        job = await get_article_job(session, job_id)
        if job.status != IngestionJobStatus.RUNNING or job.next_page == 1:
            raise RuntimeError("No active scan with committed pages")
        rows = await get_article_items(session, job_id)
        observed = {row.upstream_id for row in rows if row.action is not None}
        if len(observed) != job.expected_total:
            raise RuntimeError("Incomplete committed article inventory")

        for upstream_id in sorted(inventory.keys() - observed):
            snapshot = inventory[upstream_id]
            session.add(
                IngestionJobItem(
                    job_id=job_id,
                    source_type=SourceType.ARTICLE,
                    upstream_id=upstream_id,
                    source_id=snapshot.article_id,
                    title=snapshot.title,
                    is_missing=True,
                    snapshot_ingested_at=snapshot.last_ingestion_time,
                    snapshot_deleted_at=snapshot.deleted_at,
                )
            )
        job.status = IngestionJobStatus.COMPLETED
        job.inventory_complete = True
        job.finished_at = datetime.now(UTC)


async def _fail_article_scan(
    session_factory: SessionFactory,
    job_id: int,
    failed: ArticleScanItem | None,
) -> None:
    async with session_factory.begin() as session:
        await lock_article_inventory(session)
        job = await get_article_job(session, job_id)
        if job.status != IngestionJobStatus.RUNNING:
            return
        job.status = IngestionJobStatus.FAILED
        job.finished_at = datetime.now(UTC)
        if failed is None:
            return
        # An unrepresentable upstream value must not roll back the job failure.
        try:
            async with session.begin_nested():
                session.add(
                    IngestionJobItem(
                        job_id=job_id,
                        source_type=SourceType.ARTICLE,
                        upstream_id=failed.upstream_id,
                        source_id=failed.article_id,
                        title=failed.title,
                        failed=True,
                    )
                )
        except DBAPIError as exc:
            pr(
                {"job_id": job_id, "error_type": type(exc).__name__},
                "ArticleMirror.failure_item.unavailable",
            )


async def scan_articles(
    session_factory: SessionFactory,
    client: IOQSArticleClient,
    *,
    job_id: int | None = None,
) -> ArticleScanResult:
    if job_id is not None:
        return await get_article_scan_result(session_factory, job_id)

    title = "ArticleMirror.scan_articles.inventory"
    started_at = perf_counter()
    job_id = await start_article_scan(session_factory, client.page_size)
    try:
        pr({"status": "started", "job_id": job_id}, title)
        async with session_factory() as session:
            inventory = await get_article_inventory(session)
        async for page in client.iter_pages():
            await mirror_page(
                session_factory,
                job_id=job_id,
                page=page,
                inventory=inventory,
            )
        await _complete_article_scan(session_factory, job_id, inventory)
    except (Exception, CancelledError) as exc:
        failed = exc.item if isinstance(exc, ArticleWriteError) else None
        pr(
            {"status": "failed", "job_id": job_id, "error_type": type(exc).__name__},
            title,
        )
        await _fail_article_scan(session_factory, job_id, failed)
        if isinstance(exc, ArticleWriteError) and exc.__cause__ is not None:
            raise exc.__cause__ from None
        raise

    result = await get_article_scan_result(session_factory, job_id)
    pr(
        {
            "status": "success",
            "job_id": job_id,
            "pages": result.pages,
            "observed": result.observed,
            "missing": result.missing_count,
            "failed": result.failed,
            "actions": {
                action.value: len(items) for action, items in result.by_action().items()
            },
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )
    return result


async def run_article_scan(
    session_factory: SessionFactory,
    settings: Settings,
    *,
    job_id: int | None = None,
) -> ArticleScanResult:
    async with httpx.AsyncClient() as http_client:
        client = IOQSArticleClient(client=http_client, settings=settings)
        return await scan_articles(session_factory, client, job_id=job_id)


async def hard_delete_reviewed_article(
    session_factory: SessionFactory,
    *,
    job_id: int,
    upstream_id: int,
    confirmed: bool,
) -> bool:
    if confirmed is not True:
        raise ValueError("Manual deletion confirmation is required")
    async with session_factory.begin() as session:
        candidate = await get_review_candidate(session, job_id, upstream_id)
        await lock_article_identity(session, upstream_id)
        article = await get_article_for_update(session, upstream_id)
        if article is None:
            return False
        validate_article_snapshot(article, missing_snapshot(candidate))
        await retire_article_chunks(session, article)
        await session.delete(article)
    pr(
        {"status": "success", "job_id": job_id, "upstream_id": upstream_id},
        "ArticleMirror.hard_delete_reviewed_article.delete",
    )
    return True
