"""Validate IOQS page metadata and inventory coverage."""

from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from time import perf_counter

from src.articles.models.storage import SourceType
from src.core.diagnostics.debug import pr
from src.ingestion.schemas.ioqs import IOQSPage, IOQSRecord


class IOQSError(Exception):
    """Base exception for IOQS client failures."""


class IOQSPaginationError(IOQSError):
    """The received pages cannot establish complete inventory coverage."""


def validate_page_metadata[
    Record: IOQSRecord
](
    result: IOQSPage[Record],
    expected_page: int,
    page_size: int,
    source_type: SourceType,
) -> None:
    # With total=5 and page_size=2, expected_page=3 must contain only record 5.
    title = "IOQS.validate_page_metadata"

    offset = (expected_page - 1) * page_size
    pr(
        {
            "status": "started",
            "page": expected_page,
            "total": result.total,
            "offset": offset,
        },
        title,
    )

    if result.total == 0:
        pr({"status": "failed", "reason": "empty_inventory"}, title)
        raise IOQSPaginationError(f"Empty IOQS {source_type.value} inventory")

    if expected_page < 1 or expected_page > result.last_page:
        pr(
            {
                "status": "failed",
                "requested_page": expected_page,
                "last_page": result.last_page,
            },
            title,
        )

        raise IOQSPaginationError(
            f"Page {expected_page} exceeds inventory bounds 1–{result.last_page}"
        )

    expected_last_page = (result.total + page_size - 1) // page_size
    expected_count = max(0, min(page_size, result.total - offset))
    checks = {
        "current_page": (expected_page, result.current_page),
        "per_page": (page_size, result.per_page),
        "last_page": (expected_last_page, result.last_page),
        "record_count": (expected_count, len(result.data)),
        "from": (offset + 1 if expected_count else None, result.from_position),
        "to": (offset + expected_count if expected_count else None, result.to_position),
    }

    for field, (expected, actual) in checks.items():
        matched = expected == actual

        pr(
            {
                "status": "success" if matched else "failed",
                "field": field,
                "expected": expected,
                "actual": actual,
            },
            title,
        )

        if not matched:
            raise IOQSPaginationError(
                f"Invalid {field} on page {expected_page}: "
                f"expected {expected}, received {actual}"
            )

    pr(
        {
            "status": "success",
            "page": expected_page,
            "checks_passed": len(checks),
        },
        title,
    )


def validate_inventory_page[
    Record: IOQSRecord
](
    result: IOQSPage[Record],
    page_number: int,
    expected_total: int,
    seen_ids: set[int],
) -> set[int]:
    """Return this page's IDs only after all inventory checks pass."""
    if result.total != expected_total:
        raise IOQSPaginationError(
            f"Inventory total changed from {expected_total} to {result.total}"
        )

    id_counts = Counter(record.id for record in result.data)

    duplicates = sorted(
        upstream_id for upstream_id, count in id_counts.items() if count > 1
    )

    if duplicates:
        raise IOQSPaginationError(
            f"Duplicate IDs within page {page_number}: {duplicates}"
        )

    page_ids = set(id_counts)
    repeated_ids = seen_ids.intersection(page_ids)

    if repeated_ids:
        raise IOQSPaginationError(
            f"Previously received IDs on page {page_number}: {sorted(repeated_ids)}"
        )

    return page_ids


def validate_inventory_coverage(seen_ids: set[int], expected_total: int) -> None:
    """Require one distinct ID for every advertised record."""
    if len(seen_ids) != expected_total:
        raise IOQSPaginationError(
            f"Incomplete inventory: expected {expected_total}, "
            f"received {len(seen_ids)}"
        )


async def inventory_pages[
    Record: IOQSRecord
](
    fetch_page: Callable[[int], Awaitable[IOQSPage[Record]]],
    validate_page: Callable[[IOQSPage[Record], int], None],
    source_type: SourceType,
) -> AsyncIterator[IOQSPage[Record]]:
    # For a total of 3 and page_size=2, yield two validated pages before
    # authorizing reconciliation. A repeated ID aborts the scan.
    title = f"IOQS.{source_type.value}.inventory"
    started_at = perf_counter()
    page_number = 1
    expected_total = None
    seen_ids: set[int] = set()
    try:
        while True:
            result = await fetch_page(page_number)
            validate_page(result, page_number)
            if expected_total is None:
                expected_total = result.total
            page_ids = validate_inventory_page(
                result, page_number, expected_total, seen_ids
            )
            seen_ids.update(page_ids)
            pr(
                {
                    "status": "success",
                    "page": page_number,
                    "last_page": result.last_page,
                    "received": len(seen_ids),
                    "total": expected_total,
                    "remaining": expected_total - len(seen_ids),
                    "progress_percent": (
                        round(len(seen_ids) / expected_total * 100, 2)
                        if expected_total
                        else 100.0
                    ),
                },
                title,
            )
            yield result
            if page_number == result.last_page:
                break
            page_number += 1
        validate_inventory_coverage(seen_ids, expected_total)
    except IOQSError as exc:
        pr(
            {
                "status": "failed",
                "page": page_number,
                "received": len(seen_ids),
                "expected": expected_total,
                "error_type": type(exc).__name__,
            },
            title,
        )
        raise
    pr(
        {
            "status": "success",
            "pages": page_number,
            "records": len(seen_ids),
            "duration_seconds": round(perf_counter() - started_at, 2),
        },
        title,
    )
