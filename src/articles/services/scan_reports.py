"""Reconstruct historical article scan results from committed jobs and items."""

from dataclasses import dataclass

from src.articles.repositories.articles import ArticleSnapshot
from src.articles.services.lifecycle import MirrorAction
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobItem,
    IngestionJobStatus,
    IngestionMode,
    IngestionPhase,
)
from src.ingestion.repositories.job_items import get_article_items
from src.ingestion.repositories.jobs import get_article_job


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
                MissingArticle(row.upstream_id, row.title, build_missing_snapshot(row))
                for row in rows
                if row.is_missing
            ),
        )


def build_missing_snapshot(item: IngestionJobItem) -> ArticleSnapshot:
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
