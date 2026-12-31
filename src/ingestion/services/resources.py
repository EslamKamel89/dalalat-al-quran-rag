"""Prepare a validated page for resource-specific writes."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.models.storage import SourceType
from src.articles.services.lifecycle import MirrorAction
from src.ingestion.schemas.ioqs import IOQSRecord
from src.ingestion.schemas.resources import (
    InventorySnapshot,
    ResourceHandler,
    ResourceInput,
)


@dataclass(frozen=True, slots=True)
class ScanOperations[Record: IOQSRecord, Metadata, Snapshot: InventorySnapshot]:
    """Bind one resource's mapping and writes to the shared transactions."""

    source_type: SourceType
    handler: ResourceHandler[Record, Metadata]
    load_inventory: Callable[[AsyncSession], Awaitable[dict[int, Snapshot]]]
    mirror: Callable[
        [AsyncSession, ResourceInput[Metadata], Snapshot | None],
        Awaitable[tuple[int, MirrorAction]],
    ]
    remove_missing: Callable[[AsyncSession, int, Snapshot], Awaitable[None]]


def ordered_inputs[
    Record, Metadata
](
    handler: ResourceHandler[Record, Metadata],
    records: tuple[Record, ...],
) -> list[
    ResourceInput[Metadata]
]:
    # Acquire locks in the same order even if IOQS returns 818 before 817.
    inputs = (handler.map_record(record) for record in records)
    return sorted(inputs, key=lambda item: item.upstream_id)
