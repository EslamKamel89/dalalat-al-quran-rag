from collections import Counter
from collections.abc import AsyncIterator
from time import perf_counter

import httpx
from pydantic import ValidationError

from src.articles.schemas.ioqs import IOQSArticlePage
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr

ARTICLES_URL = "https://ioqs.org/control-panel/api/v1/get-mcp-articles"


class IOQSError(Exception):
    """Base exception for IOQS client failures."""


class IOQSRequestError(IOQSError):
    """The upstream request could not be completed."""


class IOQSResponseError(IOQSError):
    """The upstream response violates the expected contract."""


class IOQSPaginationError(IOQSError):
    """The received pages cannot establish complete inventory coverage."""


class IOQSArticleClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
    ) -> None:
        self.client = client
        self.page_size = settings.ioqs_page_size
        self.timeout = settings.ioqs_timeout_seconds
        self.debug = settings.pr_debug
        self.log_payload = (
            settings.environment == "development"
            and self.debug
            and settings.ioqs_log_payload
        )

        pr(
            {
                "status": "success",
                "endpoint": ARTICLES_URL,
                "page_size": self.page_size,
                "timeout_seconds": self.timeout,
                "log_payload": self.log_payload,
            },
            "IOQSArticleClient.__init__.configuration",
        )

    async def fetch_page(self, page: int) -> IOQSArticlePage:
        title = "IOQSArticleClient.fetch_page.request"

        if type(page) is not int or page < 1:
            pr(
                {
                    "status": "failed",
                    "page": page,
                    "type": type(page).__name__,
                },
                title,
            )
            raise ValueError("Page must be a positive integer")

        url = f"{ARTICLES_URL}/{self.page_size}/{page}"

        pr(
            {
                "status": "started",
                "method": "GET",
                "url": url,
                "page": page,
                "limit": self.page_size,
                "timeout_seconds": self.timeout,
            },
            title,
        )

        started_at = perf_counter()

        try:
            response = await self.client.get(
                url,
                headers={"Accept": "application/json"},
                timeout=self.timeout,
                follow_redirects=False,
            )

            pr(
                {
                    "status": "received",
                    "url": str(response.url),
                    "status_code": response.status_code,
                    "duration_ms": round((perf_counter() - started_at) * 1000, 2),
                    "content_type": response.headers.get("content-type"),
                    "response_bytes": len(response.content),
                    "rate_limit": response.headers.get("x-ratelimit-limit"),
                    "rate_remaining": response.headers.get("x-ratelimit-remaining"),
                    "retry_after": response.headers.get("retry-after"),
                },
                "IOQSArticleClient.fetch_page.response",
            )

            response.raise_for_status()

        except httpx.HTTPStatusError as exc:
            pr(
                {
                    "status": "failed",
                    "page": page,
                    "url": url,
                    "status_code": exc.response.status_code,
                    "error_type": type(exc).__name__,
                },
                title,
            )

            raise IOQSRequestError(
                f"IOQS returned HTTP {exc.response.status_code} " f"for page {page}"
            ) from exc

        except httpx.RequestError as exc:
            pr(
                {
                    "status": "failed",
                    "page": page,
                    "url": url,
                    "error_type": type(exc).__name__,
                    "duration_ms": round((perf_counter() - started_at) * 1000, 2),
                },
                title,
            )

            raise IOQSRequestError(f"IOQS request failed for page {page}") from exc

        content_type = (
            response.headers.get("content-type", "").partition(";")[0].strip().lower()
        )

        if content_type != "application/json":
            pr(
                {
                    "status": "failed",
                    "page": page,
                    "expected": "application/json",
                    "actual": content_type,
                },
                "IOQSArticleClient.fetch_page.content_type",
            )

            raise IOQSResponseError(f"Unexpected content type: {content_type}")

        try:
            result = IOQSArticlePage.model_validate_json(response.content)

        except ValidationError as exc:
            pr(
                {
                    "status": "failed",
                    "page": page,
                    "error_count": exc.error_count(),
                    "errors": exc.errors(
                        include_input=False,
                        include_context=False,
                        include_url=False,
                    ),
                },
                "IOQSArticleClient.fetch_page.validation",
            )

            raise IOQSResponseError(
                f"Invalid article response on page {page}"
            ) from None

        pr(
            {
                "status": "success",
                "current_page": result.current_page,
                "last_page": result.last_page,
                "per_page": result.per_page,
                "total": result.total,
                "from": result.from_position,
                "to": result.to_position,
                "records": len(result.data),
            },
            "IOQSArticleClient.fetch_page.parsing",
        )

        if self.log_payload:
            pr(
                [
                    {
                        "id": article.id,
                        "enabled": article.enabled,
                        "description_length": len(article.description or ""),
                        "updated_at": article.updated_at,
                        "deleted_at": article.deleted_at,
                    }
                    for article in result.data
                ],
                "IOQSArticleClient.fetch_page.articles",
            )

        return result

    def validate_page(
        self,
        result: IOQSArticlePage,
        expected_page: int,
    ) -> None:
        title = "IOQSArticleClient.validate_page.pagination"

        expected_last_page = max(
            1,
            (result.total + self.page_size - 1) // self.page_size,
        )

        offset = (expected_page - 1) * self.page_size

        expected_count = max(
            0,
            min(self.page_size, result.total - offset),
        )

        expected_from = offset + 1 if expected_count else None
        expected_to = offset + expected_count if expected_count else None

        checks = {
            "current_page": (expected_page, result.current_page),
            "per_page": (self.page_size, result.per_page),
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

    async def iter_pages(self) -> AsyncIterator[IOQSArticlePage]:
        title = "IOQSArticleClient.iter_pages.inventory"

        page_number = 1
        expected_total: int | None = None
        seen_ids: set[int] = set()
        started_at = perf_counter()

        pr(
            {
                "status": "started",
                "page_size": self.page_size,
            },
            title,
        )

        try:
            while True:
                result = await self.fetch_page(page_number)

                self.validate_page(result, page_number)

                if expected_total is None:
                    expected_total = result.total

                    pr(
                        {
                            "total_articles": expected_total,
                            "total_pages": result.last_page,
                        },
                        "IOQSArticleClient.iter_pages.baseline",
                    )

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
                        f"Duplicate IDs within page " f"{page_number}: {duplicates}"
                    )

                page_ids = set(id_counts)
                repeated_ids = seen_ids.intersection(page_ids)

                if repeated_ids:
                    raise IOQSPaginationError(
                        f"Previously received article IDs on page "
                        f"{page_number}: {sorted(repeated_ids)}"
                    )

                seen_ids.update(page_ids)

                progress = (
                    len(seen_ids) / expected_total * 100 if expected_total else 100.0
                )

                pr(
                    {
                        "status": "success",
                        "page": page_number,
                        "last_page": result.last_page,
                        "article_ids": sorted(page_ids),
                        "received": len(seen_ids),
                        "remaining": expected_total - len(seen_ids),
                        "total": expected_total,
                        "progress_percent": round(progress, 2),
                    },
                    "IOQSArticleClient.iter_pages.progress",
                )

                yield result

                if page_number == result.last_page:
                    break

                page_number += 1

            if len(seen_ids) != expected_total:
                raise IOQSPaginationError(
                    f"Incomplete inventory: expected {expected_total}, "
                    f"received {len(seen_ids)}"
                )

        except IOQSError as exc:
            pr(
                {
                    "status": "failed",
                    "page": page_number,
                    "received": len(seen_ids),
                    "expected": expected_total,
                    "error_type": type(exc).__name__,
                    "duration_seconds": round(perf_counter() - started_at, 2),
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
