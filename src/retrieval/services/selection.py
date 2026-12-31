"""Select whole passages from candidates already ordered by distance and chunk ID."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, FiniteFloat

from src.articles.models.storage import SourceType
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.retrieval.repositories.candidates import Candidate


class Evidence(BaseModel):
    rank: int
    score: FiniteFloat
    metric: Literal["cosine_similarity"] = "cosine_similarity"
    distance: FiniteFloat
    distance_metric: Literal["l2"] = "l2"
    source_type: SourceType
    source_id: int
    upstream_id: int
    title: str
    generation_id: int
    chunk_id: int
    chunk_index: int
    chunk_text: str
    section: str | None
    start_offset: int | None
    end_offset: int | None
    token_count: int | None
    embedding: EmbeddingConfiguration
    retrieval_version: str
    chunk_url: str
    metadata: dict[str, str | int | None]


@dataclass(frozen=True, slots=True)
class SelectionLimits:
    top_n_chunks: int
    per_source: int
    token_budget: int
    min_similarity: float


def select_passages(
    candidates: list[Candidate],
    limits: SelectionLimits,
) -> list[Candidate]:
    # Stored token_count includes title and section. With 120 tokens left,
    # skip a 160-token passage so a later 90-token passage can still fit.
    remaining = limits.token_budget
    selected: list[Candidate] = []
    for row in candidates:
        # Later rows can only have equal or lower similarity.
        if row.cosine_similarity < limits.min_similarity:
            break
        if row.token_count is None or not 0 < row.token_count <= remaining:
            continue
        same_source = [item for item in selected if item.source_id == row.source_id]
        if len(same_source) >= limits.per_source:
            continue
        if any(_near_duplicate(row, item) for item in same_source):
            continue
        selected.append(row)
        remaining -= row.token_count
        if len(selected) == limits.top_n_chunks:
            break
    return selected


def _near_duplicate(row: Candidate, item: Candidate) -> bool:
    if row.chunk_text == item.chunk_text:
        return True
    if row.generation_id != item.generation_id:
        return False
    start, end = row.start_offset, row.end_offset
    other_start, other_end = item.start_offset, item.end_offset
    if start is None or end is None or other_start is None or other_end is None:
        return False
    # [80, 120) shares 20 of its 40 characters with [0, 100). Suppress it,
    # while [90, 190) shares only 10 of 100 and adds a distinct passage.
    shared = min(end, other_end) - max(start, other_start)
    shorter = min(end - start, other_end - other_start)
    return shorter > 0 and shared * 2 >= shorter
