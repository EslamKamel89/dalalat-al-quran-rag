from collections.abc import Iterator
from dataclasses import dataclass

from langchain_core.documents import Document

from src.articles.services.passages import get_metadata
from src.articles.services.tokenization import build_embedding_input, count_tokens
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


@dataclass(frozen=True, slots=True)
class ChunkRange:
    """A continuous range within the reconstructed readable article."""

    start_offset: int
    end_offset: int
    section: str | None


def assemble_chunk_ranges(
    *,
    configuration: EmbeddingConfiguration,
    groups: list[list[Document]],
    article_text: str,
    article_title: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[ChunkRange]:
    """Assemble contiguous chunk ranges independently within each section."""
    ranges: list[ChunkRange] = []

    for group in groups:
        if not group:
            continue
        section = get_metadata(group[0])["section"]
        for start_offset, end_offset in _group_ranges(
            configuration=configuration,
            group=group,
            text=article_text,
            article_title=article_title,
            limit=chunk_size,
            overlap=chunk_overlap,
        ):
            ranges.append(
                ChunkRange(
                    start_offset=start_offset,
                    end_offset=end_offset,
                    section=section,
                )
            )
    return ranges


def _group_ranges(
    *,
    configuration: EmbeddingConfiguration,
    group: list[Document],
    text: str,
    article_title: str,
    limit: int,
    overlap: int,
) -> Iterator[tuple[int, int]]:
    """
    Greedily combine prepared passages within one section.
    Think of _group_ranges() as a sliding window over the article text.
    It expands the window until adding another passage would exceed 640
    tokens, then repeats only complete passages within the overlap limit.
    """
    first = get_metadata(group[0])

    start = first["start_offset"]
    end = first["end_offset"]

    def fits(left: int, right: int) -> bool:
        """
        If I take the article text between these two character positions
        and add its embedding prefix, will it fit within 640 tokens?
        """
        embedding_input = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=article_title,
            section=first["section"],
            content=text[left:right],
        )

        return count_tokens(embedding_input, encoding=configuration.encoding) <= limit

    # Start from the second part because the first part already initializes
    # the current chunk and was validated during passage preparation.
    #
    # Example: group = [P0, P1, P2, P3]
    # Initialization: P0                  -> Already fits
    # Iteration 1:    P0 + P1             -> Does it fit?
    # Iteration 2:    P0 + P1 + P2        -> Does it fit?
    # Iteration 3:    P0 + P1 + P2 + P3   -> Does it fit?
    #
    # If adding a part exceeds the token budget, finalize the current
    # chunk and start a new one with the appropriate overlap.
    for index, part in enumerate(group[1:], start=1):
        metadata = get_metadata(part)
        next_end = metadata["end_offset"]

        if not fits(start, next_end):
            yield start, end

            new_start = metadata["start_offset"]

            # A 117-token paragraph cannot supply a 64-token suffix. Keep
            # new_start at the next paragraph unless a whole suffix fits.
            if overlap:
                for previous in range(index - 1, -1, -1):
                    candidate = get_metadata(group[previous])
                    left = candidate["start_offset"]
                    if left < start or candidate.get("is_split"):
                        break
                    repeated = count_tokens(
                        text[left:end], encoding=configuration.encoding
                    )
                    if repeated > overlap:
                        break
                    if not fits(left, next_end):
                        break
                    new_start = left

            start = new_start

        end = next_end

    yield start, end
