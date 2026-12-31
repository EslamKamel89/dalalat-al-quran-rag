from enum import StrEnum

from src.articles.models.storage import Article
from src.articles.services.handler import ArticleInput


class MirrorAction(StrEnum):
    INSERT = "insert"
    UPDATE = "update"
    UNCHANGED = "unchanged"
    SOFT_DELETE = "soft_delete"
    STALE = "stale"
    RESTORE = "restore"


def classify_article(
    existing: Article | None,
    incoming: ArticleInput,
) -> MirrorAction:
    if existing is None:
        return MirrorAction.INSERT

    # Handle explicit soft deletion.
    if incoming.deleted_at is not None:
        if existing.deleted_at is not None:
            if incoming.deleted_at <= existing.deleted_at:
                return MirrorAction.UNCHANGED

        if (
            existing.updated_at is not None
            and incoming.deleted_at < existing.updated_at
        ):
            return MirrorAction.STALE

        return MirrorAction.SOFT_DELETE

    # Restore previously deleted articles regardless of timestamp cutoff.
    if existing.deleted_at is not None:
        return MirrorAction.RESTORE

    if incoming.updated_at is None:
        return MirrorAction.UNCHANGED

    # Reject older upstream versions.
    if existing.updated_at is not None and incoming.updated_at < existing.updated_at:
        return MirrorAction.STALE

    # Prevent reprocessing the same upstream version.
    if incoming.updated_at == existing.updated_at:
        return MirrorAction.UNCHANGED

    # Apply the approved local ingestion cutoff.
    if incoming.updated_at > existing.last_ingestion_time:
        return MirrorAction.UPDATE

    return MirrorAction.UNCHANGED
