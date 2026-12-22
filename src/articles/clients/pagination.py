"""Validate IOQS article page metadata and inventory coverage."""

from collections import Counter

from src.articles.schemas.ioqs import IOQSArticlePage
from src.core.diagnostics.debug import pr


class IOQSError(Exception):
    """Base exception for IOQS client failures."""


class IOQSPaginationError(IOQSError):
    """The received pages cannot establish complete inventory coverage."""


def validate_page_metadata(
    result: IOQSArticlePage,
    expected_page: int,
    page_size: int,
) -> None:
    # With total=5 and page_size=2, expected_page=3 must contain only record 5.
    title = "IOQSArticleClient.validate_page.pagination"

    expected_last_page = max(
        1,
        (result.total + page_size - 1) // page_size,
    )

    offset = (expected_page - 1) * page_size

    expected_count = max(
        0,
        min(page_size, result.total - offset),
    )

    expected_from = offset + 1 if expected_count else None
    expected_to = offset + expected_count if expected_count else None

    checks = {
        "current_page": (expected_page, result.current_page),
        "per_page": (page_size, result.per_page),
        "last_page": (expected_last_page, result.last_page),
        "record_count": (expected_count, len(result.data)),
        "from": (expected_from, result.from_position),
        "to": (expected_to, result.to_position),
    }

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
        raise IOQSPaginationError("Empty IOQS article inventory")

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
            f"Page {expected_page} exceeds inventory bounds "
            f"1–{result.last_page}"
        )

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


def validate_inventory_page(
    result: IOQSArticlePage,
    page_number: int,
    expected_total: int,
    seen_ids: set[int],
) -> set[int]:
    """Return this page's IDs only after all inventory checks pass."""
    if result.total != expected_total:
        raise IOQSPaginationError(
            f"Inventory total changed from "
            f"{expected_total} to {result.total}"
        )

    id_counts = Counter(article.id for article in result.data)

    duplicates = sorted(
        article_id for article_id, count in id_counts.items() if count > 1
    )

    if duplicates:
        raise IOQSPaginationError(
            f"Duplicate IDs within page {page_number}: {duplicates}"
        )

    page_ids = set(id_counts)
    repeated_ids = seen_ids.intersection(page_ids)

    if repeated_ids:
        raise IOQSPaginationError(
            f"Previously received article IDs on page "
            f"{page_number}: {sorted(repeated_ids)}"
        )

    return page_ids


def validate_inventory_coverage(seen_ids: set[int], expected_total: int) -> None:
    """Require one distinct ID for every advertised article."""
    if len(seen_ids) != expected_total:
        raise IOQSPaginationError(
            f"Incomplete inventory: expected {expected_total}, "
            f"received {len(seen_ids)}"
        )
