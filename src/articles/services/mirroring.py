from asyncio import CancelledError, create_task, shield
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
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.jobs import (
    get_article_items,
    get_article_job,
    lock_article_inventory,
)
from src.ingestion.services.jobs import (
    fail_ingestion_job,
    is_phase_active,
    start_ingestion_job,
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
    incompatible_generation_id: int | None = None
    failed_phase: IngestionPhase | None = None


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
    mode: IngestionMode
    phase: IngestionPhase
    embedding_model_id: int | None
    local_items: tuple[ArticleScanItem, ...] = ()

    @property
    def inventory_applicable(self) -> bool:
        # Job 43 embeds local chunks. Its false inventory_complete means no scan.
        return self.mode != IngestionMode.EMBED_ONLY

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
        return tuple(item for item in self.items + self.local_items if item.failed)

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
        job: IngestionJob = await get_article_job(session, job_id)
        rows: list[IngestionJobItem] = await get_article_items(session, job_id)
        return ArticleScanResult(
            job_id=job_id,
            status=job.status,
            mode=job.mode,
            phase=job.phase,
            embedding_model_id=job.embedding_model_id,
            pages=job.next_page - 1,
            inventory_complete=job.inventory_complete,
            items=tuple(
                ArticleScanItem(
                    article_id=row.source_id,
                    upstream_id=row.upstream_id,
                    title=row.title,
                    action=row.action,
                    failed=row.failed,
                    failed_phase=row.failed_phase,
                )
                for row in rows
                if not row.is_missing and not row.local_only
            ),
            local_items=tuple(
                ArticleScanItem(
                    article_id=row.source_id,
                    upstream_id=row.upstream_id,
                    title=row.title,
                    action=None,
                    failed=row.failed,
                    failed_phase=row.failed_phase,
                    incompatible_generation_id=row.incompatible_generation_id,
                )
                for row in rows
                if row.local_only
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


async def start_article_scan(
    session_factory: SessionFactory,
    page_size: int,
) -> int:
    """Start a standalone synchronization job."""

    # scan_articles() without a job_id starts a new standalone scan.
    # Job 41 synchronizes IOQS articles and stops after inventory completion.
    return await start_ingestion_job(
        session_factory,
        mode=IngestionMode.SYNC_ONLY,
        initial_phase=IngestionPhase.SYNCHRONIZE,
        page_size=page_size,
    )


async def _complete_article_synchronization(
    session_factory: SessionFactory,
    job_id: int,
    inventory: dict[int, ArticleSnapshot],
) -> None:
    """Finalize inventory and complete or advance the job atomically."""
    async with session_factory.begin() as session:
        await lock_article_inventory(session)
        job: IngestionJob = await get_article_job(session, job_id)

        # Job 42 must still be synchronizing and have committed
        # at least one page before automatic deletion is authorized.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE) or job.next_page == 1:
            raise RuntimeError("No active scan with committed pages")
        rows: list[IngestionJobItem] = await get_article_items(session, job_id)
        observed: set[int] = {row.upstream_id for row in rows if row.action is not None}
        if not observed:
            raise RuntimeError("Cannot finalize an empty article inventory")
        if len(observed) != job.expected_total:
            raise RuntimeError("Incomplete committed article inventory")

        for upstream_id in sorted(inventory.keys() - observed):
            snapshot = inventory[upstream_id]
            await lock_article_identity(session, upstream_id)
            article = await get_article_for_update(session, upstream_id)
            if article is None:
                raise ArticleSnapshotConflict("Article disappeared during the scan")
            validate_article_snapshot(article, snapshot)
            await retire_article_chunks(session, article)
            await session.delete(article)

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

        # The complete inventory and all missing-article deletions
        # commit together with the resulting job state.
        job.inventory_complete = True

        if job.mode == IngestionMode.SYNC_ONLY:
            # Job 41 requested synchronization only.
            # Its final phase remains SYNCHRONIZE.
            job.status = IngestionJobStatus.COMPLETED
            job.finished_at = datetime.now(UTC)
        else:
            # Job 42 requested FULL ingestion.
            # Its existing RUNNING status and null finished_at remain
            # unchanged while phase advances to PREPARE.
            job.phase = IngestionPhase.PREPARE


async def _fail_article_synchronization(
    session_factory: SessionFactory,
    job_id: int,
    failed: ArticleScanItem | None,
) -> None:
    async with session_factory.begin() as session:
        await lock_article_inventory(session)
        job = await get_article_job(session, job_id)

        # A delayed synchronization failure must not fail job 42
        # after inventory completion moved it into PREPARE.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE):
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
                        # Job 42 could not mirror upstream article 17.
                        # The page rolled back, so action remains None
                        # and failed_phase records where the write failed.
                        failed=True,
                        failed_phase=IngestionPhase.SYNCHRONIZE,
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
    """Start a standalone synchronization or read a saved report."""
    # job_id=41 replays its saved report without another IOQS request.
    if job_id is not None:
        return await get_article_scan_result(session_factory, job_id)

    job_id = await start_article_scan(session_factory, client.page_size)
    return await synchronize_articles(session_factory, client, job_id=job_id)


async def synchronize_articles(
    session_factory: SessionFactory,
    client: IOQSArticleClient,
    *,
    job_id: int,
) -> ArticleScanResult:
    """Synchronize a fresh running job using its existing durable identity."""
    title = "ArticleMirror.synchronize_articles"
    started_at = perf_counter()

    # Reject invalid invocations without failing another phase or a partial scan.
    async with session_factory.begin() as session:
        job = await get_article_job(session, job_id)
        # FULL job 42 can start here. EMBED_ONLY job 43 never contacts IOQS.
        if not is_phase_active(job, IngestionPhase.SYNCHRONIZE):
            raise RuntimeError("Job is not eligible for synchronization")
        if job.page_size != client.page_size:
            raise ValueError("IOQS page size does not match the ingestion job")
        # next_page=2 means page 1 already committed. Recovery owns that checkpoint.
        if job.next_page != 1 or job.expected_total is not None:
            raise RuntimeError("Synchronization has already started")

    try:
        pr({"status": "started", "job_id": job_id}, title)
        async with session_factory() as session:
            inventory: dict[int, ArticleSnapshot] = await get_article_inventory(session)
        async for page in client.iter_pages():
            await mirror_page(
                session_factory,
                job_id=job_id,
                page=page,
                inventory=inventory,
            )
        # Job 42 advances to PREPARE with the same job_id and committed inventory.
        finalization = create_task(
            _complete_article_synchronization(session_factory, job_id, inventory)
        )
        try:
            await shield(finalization)
        except CancelledError:
            # If job 42 committed PREPARE while cancellation was pending,
            # its old SYNCHRONIZE failure handler can no longer close it.
            await finalization
            await fail_ingestion_job(
                session_factory, job_id=job_id, phase=IngestionPhase.PREPARE
            )
            raise
    except (Exception, CancelledError) as exc:
        failed = exc.item if isinstance(exc, ArticleWriteError) else None
        pr(
            {"status": "failed", "job_id": job_id, "error_type": type(exc).__name__},
            title,
        )
        await _fail_article_synchronization(session_factory, job_id, failed)
        if isinstance(exc, ArticleWriteError) and exc.__cause__ is not None:
            raise exc.__cause__ from None
        raise

    try:
        result = await get_article_scan_result(session_factory, job_id)
    except (Exception, CancelledError):
        # Only this invocation's successful handoff can own the PREPARE failure.
        await fail_ingestion_job(
            session_factory, job_id=job_id, phase=IngestionPhase.PREPARE
        )
        raise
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
