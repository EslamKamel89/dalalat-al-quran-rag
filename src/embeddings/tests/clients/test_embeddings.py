import asyncio
import json
from dataclasses import replace

import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic import SecretStr

from src.core.config.settings import Settings
from src.embeddings.clients import embeddings
from src.embeddings.clients.embeddings import EmbeddingResponseError, embedding_phase
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


@pytest.fixture
def configuration():
    return EmbeddingConfiguration(
        2, "openai", "text-embedding-3-large", 3072, "1", "cl100k_base", 8192, "v1"
    )


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        openai_api_key=SecretStr("test-only"),
        embedding_timeout_seconds=2,
        embedding_batch_size=2,
        embedding_concurrency=2,
    )


def mock_factory(handler, clients):
    def create(**kwargs):
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        clients.append(http)
        return AsyncOpenAI(http_client=http, **kwargs)

    return create


def test_lazy_and_limits(settings, configuration):
    def forbidden(**kwargs):
        pytest.fail("Unexpected provider initialization")

    async def verify():
        settings.openai_api_key = None
        async with embedding_phase(
            settings, configuration, client_factory=forbidden
        ) as embed:
            assert await embed([]) == []
            with pytest.raises(ValueError, match="APP_OPENAI_API_KEY"):
                await embed(["نص"])
        with pytest.raises(RuntimeError, match="closed"):
            await embed(["نص"])
        settings.openai_api_key = SecretStr("test-only")
        async with embedding_phase(
            settings,
            replace(configuration, max_input_tokens=1),
            client_factory=forbidden,
        ) as embed:
            for batch in ([""], ["  "], ["a", "b", "c"], ["a long text"], "text"):
                with pytest.raises(ValueError):
                    await embed(batch)

    asyncio.run(verify())


def test_exact_indexed_requests_and_concurrency(settings, configuration):
    clients = []
    requests = []
    active = peak = 0
    texts = [
        "عنوان المقال: فقه\nالقسم: الصيام\n\nكُتِبَ عَلَيْكُمُ",
        "عنوان المقال: ب\n\n<|endoftext|>  ",
    ]

    async def respond(request):
        nonlocal active, peak
        assert (
            request.url.host == "api.openai.com"
            and request.url.path == "/v1/embeddings"
        )
        assert request.extensions["timeout"]["read"] == 2
        payload = json.loads(request.content)
        assert payload == dict(
            input=texts,
            model=configuration.model_name,
            dimensions=3072,
            encoding_format="float",
        )
        requests.append(payload)
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx2.Response(
            200,
            json={
                "data": [
                    {"index": i, "embedding": [float(i + 1)] * 3072} for i in (1, 0)
                ]
            },
        )

    async def verify():
        async with embedding_phase(
            settings, configuration, client_factory=mock_factory(respond, clients)
        ) as embed:
            results = await asyncio.gather(*(embed(texts) for _ in range(5)))
            assert len(clients) == 1 and not clients[0].is_closed
            assert len(requests) == 5 and peak == 2
            for rows in results:
                assert [(r.index, r.vector[0]) for r in rows] == [(0, 1.0), (1, 2.0)]
        assert clients[0].is_closed

    asyncio.run(verify())


@pytest.mark.parametrize(
    "bad",
    [
        "missing",
        "duplicate",
        "bad_index",
        "range",
        "dimension",
        "nonfinite",
        "type",
        "json",
    ],
)
def test_malformed_response(settings, configuration, bad):
    clients = []

    async def respond(request):
        rows = [{"index": i, "embedding": [0.0] * 3072} for i in range(2)]
        if bad == "missing":
            rows.pop()
        elif bad == "duplicate":
            rows[1]["index"] = 0
        elif bad == "bad_index":
            rows[1]["index"] = True
        elif bad == "range":
            rows[1]["index"] = 2
        elif bad == "dimension":
            rows[1]["embedding"].pop()
        elif bad == "nonfinite":
            rows[1]["embedding"][0] = 1e100
        elif bad == "type":
            rows[0]["embedding"][1] = "0"
        elif bad == "json":
            return httpx2.Response(200, content=b"invalid")
        return httpx2.Response(200, json={"data": rows})

    async def verify():
        with pytest.raises(EmbeddingResponseError):
            async with embedding_phase(
                settings, configuration, client_factory=mock_factory(respond, clients)
            ) as embed:
                await embed(["a", "b"])
        assert len(clients) == 1 and clients[0].is_closed

    asyncio.run(verify())


@pytest.mark.parametrize("point", ["timeout", "cancel", "http", "setup"])
def test_cleanup(settings, configuration, monkeypatch, point):
    clients = []
    entered = asyncio.Event()
    if point == "timeout":
        settings.embedding_timeout_seconds = 0.05
    if point == "setup":

        def broken(**kwargs):
            raise RuntimeError("setup")

        monkeypatch.setattr(embeddings, "OpenAIEmbeddings", broken)

    async def respond(request):
        entered.set()
        if point == "http":
            return httpx2.Response(500, json={"error": {"message": "private input"}})
        await asyncio.Event().wait()

    async def work():
        async with embedding_phase(
            settings, configuration, client_factory=mock_factory(respond, clients)
        ) as embed:
            await embed(["private input"])

    async def verify():
        task = asyncio.create_task(work())
        if point == "cancel":
            await asyncio.wait_for(entered.wait(), timeout=2)
            task.cancel()
        expected = {"cancel": asyncio.CancelledError, "timeout": TimeoutError}.get(
            point, RuntimeError
        )
        with pytest.raises(expected) as caught:
            await task
        assert "private input" not in str(caught.value)
        assert len(clients) == 1 and clients[0].is_closed

    asyncio.run(verify())


def test_setup_failure_does_not_replace_owned_client(
    settings, configuration, monkeypatch
):
    clients = []

    def broken(**kwargs):
        raise RuntimeError("setup")

    async def forbidden(request):
        pytest.fail("Setup made a request")

    monkeypatch.setattr(embeddings, "OpenAIEmbeddings", broken)

    async def verify():
        async with embedding_phase(
            settings, configuration, client_factory=mock_factory(forbidden, clients)
        ) as embed:
            with pytest.raises(RuntimeError, match="setup"):
                await embed(["a"])
            with pytest.raises(RuntimeError, match="initialization failed"):
                await embed(["b"])
        assert len(clients) == 1 and clients[0].is_closed

    asyncio.run(verify())
