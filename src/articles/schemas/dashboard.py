"""Read-only dashboard projections. An omitted field was not selected for this tab."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Literal, NotRequired, TypedDict

from langchain_core.documents import Document
from markupsafe import Markup

from src.articles.models.storage import (
    ArticleIndexingStatus,
    DocumentChunk,
    DocumentGeneration,
)
from src.ingestion.models.jobs import IngestionJob, IngestionJobItem
from src.embeddings.models.embeddings import EmbeddingModel
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


class ArticleFilters(TypedDict, total=False):
    q: str
    status: ArticleIndexingStatus
    deleted: Literal["yes", "no"]
    active: Literal["yes", "no"]


class ArticleTotals(TypedDict):
    total: int
    # PostgreSQL SUM(bigint) returns numeric.
    chunks: Decimal
    vectors: Decimal
    deleted: int
    pending: int
    cleaned: int
    chunked: int
    indexed: int
    skipped: int


class ArticleMetadata(TypedDict):
    id: int
    upstream_id: int
    name: str
    indexing_status: ArticleIndexingStatus
    deleted_at: datetime | None
    last_ingestion_time: datetime


class ArticleRow(ArticleMetadata):
    chunks: int
    vectors: int


class ArticlePage(TypedDict):
    totals: ArticleTotals
    rows: list[ArticleRow]
    page: int
    pages: int
    first: int
    last: int
    numbers: range


class ArticleDetail(ArticleMetadata):
    enabled: bool | None
    active_generation_id: int | None
    seq: int | None
    series: int | None
    parent: int | None
    created_at: datetime | None
    updated_at: datetime | None
    original_length: NotRequired[int | None]
    cleaned_length: NotRequired[int | None]
    original: NotRequired[str | None]
    cleaned: NotRequired[str | None]


class PanelPage(TypedDict):
    part: int
    more: bool


class HistoryPage(PanelPage):
    rows: Sequence[tuple[IngestionJob, IngestionJobItem]]


class IndexPage(PanelPage):
    embeddings: dict[int, list[tuple[EmbeddingModel, int]]]
    versions_page: NotRequired[int]


class GenerationPage(IndexPage):
    build: None
    rows: Sequence[tuple[DocumentGeneration, EmbeddingModel | None]]


class ChunkPage(IndexPage):
    build: DocumentGeneration
    rows: Sequence[DocumentChunk]


class InputSource(TypedDict):
    name: str
    updated_at: datetime | None
    last_ingestion_time: datetime
    embedding_model_id: int | None
    source_ingested_at: datetime | None
    source_version_at: datetime | None
    chunk_version: datetime | None
    section: str | None
    content: str
    token_count: int | None


class EmbeddingPreview(TypedDict):
    config: EmbeddingConfiguration
    text: str
    prefix: str
    content: str
    content_tokens: int
    total: int
    stored: int | None
    same_snapshot: bool


class HtmlVersion(TypedDict):
    key: Literal["original", "cleaned"]
    label: str
    source: str | None
    preview: Markup | Literal[""]
    lines: list[list[tuple[str, str]]]


class ContentPanel(TypedDict, total=False):
    passages: list[Document]
    versions: list[HtmlVersion]
    change: int | None
    reduction: float | None
