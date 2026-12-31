"""One lazy, bounded OpenAI adapter per embedding pass."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from langchain_openai import OpenAIEmbeddings
from openai import APITimeoutError, AsyncOpenAI, OpenAIError

from src.ingestion.services.tokenization import count_tokens
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    validate_vector,
)


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    index: int
    vector: list[float] = field(repr=False)


EmbedBatch = Callable[[Sequence[str]], Awaitable[list[EmbeddingResult]]]


class EmbeddingInputTooLong(ValueError):
    """Input exceeded the resolved model limit before provider I/O."""


class EmbeddingResponseError(ValueError):
    """The provider response cannot be mapped safely to the request."""


def _ordered_vectors(payload: object, count: int, dimensions: int) -> list[list[float]]:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list) or len(data) != count:
        raise EmbeddingResponseError("Unexpected embedding response count")
    vectors = {}
    for row in data:
        if not isinstance(row, dict):
            raise EmbeddingResponseError("Invalid embedding result")
        index = row.get("index")
        if type(index) is not int or not 0 <= index < count or index in vectors:
            raise EmbeddingResponseError("Invalid or repeated embedding index")
        values = row.get("embedding")
        if not isinstance(values, list) or any(
            type(v) not in (float, int) for v in values
        ):
            raise EmbeddingResponseError("Invalid embedding values")
        try:
            vectors[index] = validate_vector(values, dimensions)
        except (ValueError, OverflowError) as exc:
            raise EmbeddingResponseError("Invalid embedding vector") from exc
    # For chunks [301, 407], data indices [1, 0] must still put 301 first.
    return [vectors[i] for i in range(count)]


class _IndexedEndpoint:
    """Validate indices before LangChain's aembed_documents discards them."""

    def __init__(self, client: AsyncOpenAI) -> None:
        self.client = client

    async def create(self, *, input: list[str], model: str, dimensions: int) -> dict:
        response = await self.client.embeddings.with_raw_response.create(
            input=input, model=model, dimensions=dimensions, encoding_format="float"
        )
        try:
            payload = response.http_response.json()
        except ValueError:
            raise EmbeddingResponseError("Invalid embedding JSON") from None
        vectors = _ordered_vectors(payload, len(input), dimensions)
        return {"data": [{"embedding": vector} for vector in vectors]}


class EmbeddingAdapter:
    def __init__(
        self,
        settings: Settings,
        configuration: EmbeddingConfiguration,
        client_factory: Callable[..., AsyncOpenAI],
    ) -> None:
        self._key = settings.openai_api_key
        self._batch_size = settings.embedding_batch_size
        self._timeout = settings.embedding_timeout_seconds
        self.configuration = configuration
        self._factory = client_factory
        self._slots = asyncio.Semaphore(settings.embedding_concurrency)
        self._client: AsyncOpenAI | None = None
        self._model: OpenAIEmbeddings | None = None
        self._closed = False

    def _open_model(self) -> OpenAIEmbeddings:
        if self._model is not None:
            return self._model
        # A failed LangChain constructor leaves the owned SDK client for close().
        # A second queued request must never replace that client.
        if self._client is not None:
            raise RuntimeError("Embedding adapter initialization failed")
        key = self._key
        if key is None or not key.get_secret_value().strip():
            raise ValueError("APP_OPENAI_API_KEY is required for embedding work")

        # The async key callable prevents LangChain creating a second, synchronous client.
        async def credential() -> str:
            return key.get_secret_value()

        timeout = self._timeout
        # No await during initialization. Concurrent first batches share this client.
        self._client = self._factory(
            api_key=key.get_secret_value(),
            base_url="https://api.openai.com/v1",
            timeout=timeout,
            max_retries=0,
        )
        self._model = OpenAIEmbeddings(
            api_key=credential,
            async_client=_IndexedEndpoint(self._client),
            model=self.configuration.model_name,
            dimensions=self.configuration.dimensions,
            chunk_size=self._batch_size,
            check_embedding_ctx_length=False,
            timeout=timeout,
            max_retries=0,
        )
        return self._model

    async def embed_batch(self, inputs: Sequence[str]) -> list[EmbeddingResult]:
        """Forward one preassembled batch unchanged or reject it before I/O."""
        if self._closed:
            raise RuntimeError("Embedding phase is closed")
        if isinstance(inputs, (str, bytes)) or len(inputs) > self._batch_size:
            raise ValueError("Invalid embedding batch size")
        texts = list(inputs)
        if not texts:
            return []
        total = 0
        for text in texts:
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Empty embedding input")
            size = count_tokens(text, encoding=self.configuration.encoding)
            if size > self.configuration.max_input_tokens:
                raise EmbeddingInputTooLong("Embedding input exceeds the model limit")
            total += size
        if total > 300_000:
            raise ValueError("Embedding request exceeds aggregate token limit")

        async with self._slots:
            if self._closed:
                raise RuntimeError("Embedding phase is closed")
            model = self._open_model()
            try:
                async with asyncio.timeout(self._timeout):
                    vectors = await model.aembed_documents(texts)
            except APITimeoutError:
                raise TimeoutError("Embedding request timed out") from None
            except OpenAIError:
                raise RuntimeError("Embedding provider request failed") from None
        pr(
            {"model_id": self.configuration.id, "count": len(texts)},
            "EmbeddingAdapter.embed_batch",
        )
        return [EmbeddingResult(i, vector) for i, vector in enumerate(vectors)]

    async def close(self) -> None:
        self._closed = True
        if self._client is not None:
            client, self._client = self._client, None
            self._model = None
            closing = asyncio.create_task(client.close())
            try:
                await asyncio.shield(closing)
            except asyncio.CancelledError:
                await closing
                raise


@asynccontextmanager
async def embedding_phase(
    settings: Settings,
    configuration: EmbeddingConfiguration,
    *,
    client_factory: Callable[..., AsyncOpenAI] = AsyncOpenAI,
) -> AsyncGenerator[EmbedBatch]:
    """Own a single lazy adapter until the phase finishes or is cancelled."""
    adapter = EmbeddingAdapter(settings, configuration, client_factory)
    try:
        yield adapter.embed_batch
    finally:
        await adapter.close()
