from collections.abc import AsyncIterator
from time import perf_counter

import httpx
from pydantic import ValidationError

from src.articles.models.storage import SourceType
from src.articles.schemas.ioqs import IOQSArticle, IOQSArticlePage
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.ingestion.schemas.ioqs import IOQSPage
from src.ingestion.services.pagination import IOQSError
from src.ingestion.services.pagination import IOQSPaginationError as IOQSPaginationError
from src.ingestion.services.pagination import inventory_pages, validate_page_metadata

ARTICLES_URL = "https://ioqs.org/control-panel/api/v1/get-mcp-articles"


class IOQSRequestError(IOQSError):
    """The upstream request could not be completed."""


class IOQSResponseError(IOQSError):
    """The upstream response violates the expected contract."""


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

    def validate_page(self, result: IOQSPage[IOQSArticle], expected_page: int) -> None:
        validate_page_metadata(
            result, expected_page, self.page_size, SourceType.ARTICLE
        )

    def iter_pages(self) -> AsyncIterator[IOQSPage[IOQSArticle]]:
        return inventory_pages(self.fetch_page, self.validate_page, SourceType.ARTICLE)
