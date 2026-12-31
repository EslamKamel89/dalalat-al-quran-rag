import asyncio

import httpx
import pytest

from src.articles.clients.ioqs import (
    IOQSPaginationError,
    IOQSRequestError,
    IOQSResponseError,
)
from src.ingestion.services.pagination import validate_inventory_coverage
from src.articles.tests.ingestion.ioqs import client_for, pages, record


def fetch(responses):
    async def collect():
        async with client_for(responses) as client:
            return [page async for page in client.iter_pages()]

    return asyncio.run(collect())


def test_path_pagination_and_typed_fields():
    first, second = fetch(pages([record(1), record(2, enabled=1), record(3)]))
    assert first.per_page == second.per_page == 2
    assert [item.enabled for item in first.data] == [False, True]
    assert first.data[0].updated_at.microsecond == 123456
    assert second.data[0].id == 3
    assert second.data[0].deleted_at is None
    with pytest.raises(IOQSPaginationError, match="Empty IOQS article inventory"):
        fetch(pages([]))


@pytest.mark.parametrize(
    "field,value",
    [
        ("current_page", 1),
        ("last_page", 3),
        ("per_page", 1),
        ("from", 1),
        ("to", 3),
        ("total", 5),
        ("data", []),
        ("data", [record(3)]),
        ("data", [record(1), record(4)]),
        ("data", [record(4), record(4)]),
    ],
)
def test_invalid_inventory(field, value):
    responses = pages([record(i) for i in range(1, 5)])
    responses[1][field] = value
    with pytest.raises(IOQSPaginationError):
        fetch(responses)


def test_incomplete_inventory_coverage():
    with pytest.raises(IOQSPaginationError, match="expected 3, received 2"):
        validate_inventory_coverage({17, 18}, expected_total=3)


def test_total_change_with_consistent_page_metadata():
    first = pages([record(i) for i in range(1, 5)])[0]
    second = pages([record(i) for i in range(1, 4)])[1]
    with pytest.raises(IOQSPaginationError, match="total changed"):
        fetch([first, second])


@pytest.mark.parametrize(
    "field,value",
    [
        ("deleted_at", "missing"),
        ("updated_at", "2020-01-01T12:00:00"),
        ("created_at", 1234),
        ("enabled", 2),
        ("id", True),
        ("name", None),
    ],
)
def test_invalid_article(field, value):
    item = record(1)
    if value == "missing":
        del item[field]
    else:
        item[field] = value
    with pytest.raises(IOQSResponseError):
        fetch(pages([item]))


@pytest.mark.parametrize(
    "response,error",
    [
        (httpx.ReadTimeout("timeout"), IOQSRequestError),
        (httpx.Response(503), IOQSRequestError),
        (
            httpx.Response(302, headers={"Location": "https://example.org"}),
            IOQSRequestError,
        ),
        (httpx.Response(200, text="no"), IOQSResponseError),
        (
            httpx.Response(
                200, content=b"{", headers={"Content-Type": "application/json"}
            ),
            IOQSResponseError,
        ),
    ],
)
def test_transport_and_response_errors(response, error):
    with pytest.raises(error):
        fetch([response])
