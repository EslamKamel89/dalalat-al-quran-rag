"""Resource policy used for splitting, embedding and publication checks."""

from dataclasses import dataclass
from typing import Protocol

from src.articles.models.storage import SourceType
from src.ingestion.services.passages import HEADING_TAGS


class InputBuilder(Protocol):
    def __call__(self, *, section: str | None, content: str) -> str: ...


@dataclass(frozen=True, slots=True)
class ChunkRules:
    source_type: SourceType
    build_input: InputBuilder
    heading_tags: frozenset[str] = HEADING_TAGS
