"""Parse dashboard page numbers and exact job item filters."""

from fastapi import Request

from src.ingestion.models.jobs import IngestionPhase
from src.ingestion.repositories.dashboard_items import ItemFilters


def history_page_number(page: str) -> int:
    # ?page=bad or ?page=0 returns to page 1. The history query clamps large pages.
    return max(1, int(page)) if len(page) <= 19 and page.isdecimal() else 1


def positive_id(raw: str) -> int | None:
    """Accept a positive PostgreSQL bigint without converting unbounded input."""
    if len(raw) > 19 or not raw.isdecimal():
        return None
    value = int(raw)
    return value if 0 < value < 2**63 else None


def job_item_filters(request: Request) -> ItemFilters:
    params = request.query_params
    kind = params.get("kind", "all")
    phase = params.get("failed_phase", "")
    raw = params.get("upstream_id", "").strip()
    # An invalid exact lookup must never silently return every job item.
    if kind not in ("all", "failed", "missing", "local_only"):
        return ItemFilters(error="Choose a valid item group.")
    if phase and phase not in IngestionPhase:
        return ItemFilters(error="Choose a valid failed phase.")
    upstream_id = positive_id(raw)
    if raw and upstream_id is None:
        return ItemFilters(
            error="Enter a positive upstream ID within the database range."
        )
    return ItemFilters(kind, IngestionPhase(phase) if phase else None, upstream_id)
