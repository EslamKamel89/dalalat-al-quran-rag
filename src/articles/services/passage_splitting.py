from collections.abc import Iterator
from itertools import groupby

import regex
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.articles.services.passages import (
    HEADING_TAGS,
    PASSAGE_SEPARATOR,
    get_metadata,
)
from src.articles.services.tokenization import build_embedding_input, count_tokens
from src.embeddings.repositories.embeddings import EmbeddingConfiguration


def prepare_passage_groups(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    article_title: str,
    chunk_size: int,
) -> list[list[Document]]:
    """Group passages by explicit headings and split oversized passages."""
    groups: list[list[Document]] = []
    current_group: list[Document] = []
    for passage in _whole_paragraphs(passages):
        metadata = get_metadata(passage)
        metadata["token_count"] = count_tokens(
            passage.page_content, encoding=configuration.encoding
        )
        if metadata["element_type"] in HEADING_TAGS and current_group:
            groups.append(current_group)
            current_group = []
        parts: list[Document] = _split_oversized_passage(
            configuration=configuration,
            passage=passage,
            article_title=article_title,
            chunk_size=chunk_size,
        )
        current_group.extend(parts)
    if current_group:
        groups.append(current_group)
    return groups


def _whole_paragraphs(passages: list[Document]) -> Iterator[Document]:
    """Keep line breaks inside a paragraph without changing citation offsets."""
    for index, lines in groupby(
        passages, key=lambda p: get_metadata(p).get("paragraph_index")
    ):
        if index is None:
            yield from lines
            continue
        paragraph = list(lines)
        if len(paragraph) == 1:
            yield paragraph[0]
            continue

        # "نور" [0, 3) and "الحق" [5, 9) become "نور\n\nالحق" [0, 9).
        yield Document(
            page_content=PASSAGE_SEPARATOR.join(
                line.page_content for line in paragraph
            ),
            metadata={
                **paragraph[0].metadata,
                "end_offset": get_metadata(paragraph[-1])["end_offset"],
            },
        )


def _split_oversized_passage(
    *,
    configuration: EmbeddingConfiguration,
    passage: Document,
    article_title: str,
    chunk_size: int,
) -> list[Document]:
    """Split a passage only when its complete embedding input is oversized."""
    metadata = get_metadata(passage)
    section = metadata["section"]
    content = passage.page_content
    embedding_input = build_embedding_input(
        input_format_version=configuration.input_format_version,
        article_title=article_title,
        section=section,
        content=content,
    )
    if count_tokens(embedding_input, encoding=configuration.encoding) <= chunk_size:
        return [passage]

    prefix = build_embedding_input(
        input_format_version=configuration.input_format_version,
        article_title=article_title,
        section=section,
        content="",
    )
    available_tokens = chunk_size - count_tokens(
        prefix, encoding=configuration.encoding
    )
    if available_tokens <= 0:
        raise ValueError("Embedding prefix consumes the entire chunk token budget")
    parts = _split_passage_text(
        encoding=configuration.encoding,
        content=content,
        available_tokens=available_tokens,
    )
    return _build_split_documents(
        configuration=configuration,
        passage=passage,
        parts=parts,
        article_title=article_title,
        chunk_size=chunk_size,
    )


def _split_passage_text(
    *,
    encoding: str,
    content: str,
    available_tokens: int,
) -> list[str]:
    """Split oversized text at word boundaries while preserving source text."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=available_tokens,
        chunk_overlap=0,
        length_function=lambda text: count_tokens(text, encoding=encoding),
        separators=[PASSAGE_SEPARATOR, " "],
        keep_separator="start",
        strip_whitespace=False,
    )
    pieces = splitter.split_text(content)
    parts: list[str] = []
    for piece in pieces:
        if count_tokens(piece, encoding=encoding) <= available_tokens:
            parts.append(piece)
            continue
        parts.extend(
            _split_long_word(
                encoding=encoding,
                content=piece,
                available_tokens=available_tokens,
            )
        )
    if "".join(parts) != content:
        raise ValueError("Passage splitting changed the original text")

    return parts


def _split_long_word(
    *,
    encoding: str,
    content: str,
    available_tokens: int,
) -> list[str]:
    """Split uninterrupted text without separating Unicode grapheme clusters."""

    parts: list[str] = []
    current = ""
    for grapheme in regex.findall(r"\X", content):
        candidate = current + grapheme
        if count_tokens(candidate, encoding=encoding) <= available_tokens:
            current = candidate
            continue
        if current:
            parts.append(current)
        if count_tokens(grapheme, encoding=encoding) > available_tokens:
            raise ValueError("A single grapheme exceeds the available token budget")

        current = grapheme
    if current:
        parts.append(current)

    return parts


def _build_split_documents(
    *,
    configuration: EmbeddingConfiguration,
    passage: Document,
    parts: list[str],
    article_title: str,
    chunk_size: int,
) -> list[Document]:
    """Create split documents with exact source offsets and token counts."""
    metadata = get_metadata(passage)

    documents: list[Document] = []
    current_offset = metadata["start_offset"]

    for part in parts:
        embedding_input = build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=article_title,
            section=metadata["section"],
            content=part,
        )
        if count_tokens(embedding_input, encoding=configuration.encoding) > chunk_size:
            raise ValueError(
                "Split passage exceeds the complete embedding token budget"
            )

        end_offset = current_offset + len(part)
        document = Document(
            page_content=part,
            metadata={
                **metadata,
                "is_split": True,
                "start_offset": current_offset,
                "end_offset": end_offset,
                "token_count": count_tokens(part, encoding=configuration.encoding),
            },
        )

        documents.append(document)
        current_offset = end_offset

    if current_offset != metadata["end_offset"]:
        raise ValueError("Split passage offsets do not match the original passage")

    return documents
