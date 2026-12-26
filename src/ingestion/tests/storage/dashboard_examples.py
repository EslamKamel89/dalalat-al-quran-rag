"""Typed examples for the existing authenticated dashboard fixture."""

from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from unittest.mock import AsyncMock

from bs4 import BeautifulSoup, Tag
from httpx import AsyncClient

from src.articles.models.storage import SourceType
from src.core.persistence.dependencies import SessionFactory
from src.ingestion.models.jobs import (
    IngestionJob,
    IngestionJobStatus as Status,
    IngestionPhase,
)

Dashboard = tuple[
    Callable[[Coroutine[object, object, None]], None],
    SessionFactory,
    AsyncClient,
    AsyncMock,
]
JOBS = "/diagnostics/ingestion/jobs"
STAMP = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
HX = {"HX-Request": "true"}


def article_job(status: Status, job_id: int | None = 42) -> IngestionJob:
    queued = status == Status.QUEUED
    return IngestionJob(
        id=job_id,
        source_type=SourceType.ARTICLE,
        status=status,
        page_size=10,
        phase=IngestionPhase.SYNCHRONIZE if queued else IngestionPhase.CHUNK,
        attempts=0 if queued else 1,
        started_at=None if queued else STAMP,
        created_at=STAMP,
        last_dispatch_at=STAMP,
        dispatch_attempts=1,
    )


async def read_page(
    client: AsyncClient, url: str, *, fragment: bool = False
) -> BeautifulSoup:
    response = await client.get(url, headers=HX if fragment else {})
    assert (
        response.status_code == 200 and response.headers["cache-control"] == "no-store"
    )
    html = BeautifulSoup(response.text, "html.parser")
    if fragment:
        assert not html.select("html, script, dialog")
    return html


def element(parent: Tag, selector: str) -> Tag:
    node = parent.select_one(selector)
    assert node is not None, selector
    return node


def attribute(node: Tag, name: str) -> str:
    value = node.get(name)
    assert isinstance(value, str), name
    return value
