from contextlib import asynccontextmanager

import httpx

from src.articles.clients.ioqs import IOQSArticleClient
from src.core.config.settings import Settings

VERSION = "2020-01-01T00:00:00.123456Z"


def record(identity, **changes):
    return {
        "id": identity,
        "name": f"مقال {identity}",
        "description": "<p>نص</p>",
        "updated_at": VERSION,
        "created_at": VERSION,
        "deleted_at": None,
        "enabled": 0,
        "parent": None,
        "series": 2,
        "seq": 1,
        **changes,
    }


def pages(records, size=2):
    total = len(records)
    return [
        {
            "current_page": offset // size + 1,
            "last_page": max(1, (total + size - 1) // size),
            "per_page": str(size) if not offset else size,
            "total": total,
            "from": offset + 1 if total else None,
            "to": min(total, offset + size) if total else None,
            "data": records[offset : offset + size],
        }
        for offset in range(0, total or 1, size)
    ]


@asynccontextmanager
async def client_for(responses, size=2):
    queue = iter(enumerate(responses, 1))

    async def respond(request):
        number, response = next(queue)
        assert request.method == "GET"
        assert (
            str(request.url)
            == f"https://ioqs.org/control-panel/api/v1/get-mcp-articles/{size}/{number}"
        )
        assert request.extensions["timeout"]["read"] == 7
        if isinstance(response, Exception):
            raise response
        if isinstance(response, httpx.Response):
            return response
        return httpx.Response(200, json=response)

    settings = Settings(
        _env_file=None, ioqs_page_size=size, ioqs_timeout_seconds=7, pr_debug=False
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        yield IOQSArticleClient(http, settings)


async def scan(sessions, *records):
    from src.articles.services.synchronization import scan_articles

    async with client_for(pages(records)) as client:
        return await scan_articles(sessions, client)
