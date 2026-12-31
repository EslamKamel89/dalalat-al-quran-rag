"""Validated upstream data before a local source ID exists."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from src.articles.models.storage import SourceType


@dataclass(frozen=True, slots=True)
class ResourceInput[Metadata]:
    source_type: SourceType
    upstream_id: int
    title: str
    html: str | None
    created_at: datetime | None
    updated_at: datetime | None
    deleted_at: datetime | None
    metadata: Metadata


class ResourceHandler[Record, Metadata](Protocol):
    def map_record(self, record: Record) -> ResourceInput[Metadata]: ...


class InventorySnapshot(Protocol):
    """The fields saved when an upstream record disappears."""

    @property
    def source_id(self) -> int: ...

    @property
    def title(self) -> str: ...

    @property
    def last_ingestion_time(self) -> datetime: ...

    @property
    def deleted_at(self) -> datetime | None: ...
