from collections.abc import Iterator
from typing import NotRequired, TypedDict, cast

from bs4 import BeautifulSoup, Tag
from bs4.element import NavigableString
from langchain_core.documents import Document

from src.core.diagnostics.debug import pr

HEADING_TAGS = {
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
}

BLOCK_TAGS = {
    *HEADING_TAGS,
    "p",
    "div",
    "blockquote",
    "ol",
    "ul",
    "li",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "td",
    "th",
    "caption",
    "pre",
}
PASSAGE_SEPARATOR = "\n\n"


class PassageMetadata(TypedDict):
    passage_index: int
    element_type: str
    section: str | None
    start_offset: int
    end_offset: int
    paragraph_index: NotRequired[int]
    is_split: NotRequired[bool]
    source_type: NotRequired[str]
    source_id: NotRequired[int]
    upstream_id: NotRequired[int]
    token_count: NotRequired[int]


def get_metadata(passage: Document) -> PassageMetadata:
    return cast(PassageMetadata, passage.metadata)


def _normalize_whitespace(text: str) -> str:
    """Collapse formatting whitespace while preserving readable Arabic text."""
    return " ".join(text.split())


def _iter_text_blocks(
    root: Tag,
) -> Iterator[tuple[str, str, int | None]]:
    """Yield readable text blocks in document order without duplicating text."""

    buffer: list[str] = []
    paragraph_index = -1

    def flush(element_type: str) -> Iterator[tuple[str, str, int | None]]:
        text = _normalize_whitespace("".join(buffer))
        buffer.clear()
        if text:
            yield element_type, text, paragraph_index if element_type == "p" else None

    def walk(element: Tag, element_type: str) -> Iterator[tuple[str, str, int | None]]:
        nonlocal paragraph_index
        for child in element.children:
            if isinstance(child, NavigableString):
                buffer.append(str(child))
                continue

            if not isinstance(child, Tag):
                continue

            if child.name == "br" and element_type in HEADING_TAGS:
                buffer.append(" ")
                continue

            if child.name in {"br", "hr"}:
                yield from flush(element_type)
                continue

            if child.name in BLOCK_TAGS:
                yield from flush(element_type)
                # Both lines of <p>نور<br>الحق</p> share one paragraph_index.
                if child.name == "p":
                    paragraph_index += 1
                yield from walk(child, child.name)
                yield from flush(child.name)
                continue

            # Inline formatting remains part of the current passage.
            yield from walk(child, element_type)

    yield from walk(root, "text")
    yield from flush("text")


def extract_passages(html: str) -> list[Document]:
    soup = BeautifulSoup(html, "lxml")
    root = soup.body or soup
    passages: list[Document] = []
    current_section: str | None = None
    current_offset = 0
    for element_type, text, paragraph_index in _iter_text_blocks(root):
        if element_type in HEADING_TAGS:
            current_section = text
        start_offset = current_offset
        end_offset = current_offset + len(text)
        metadata: PassageMetadata = {
            "passage_index": len(passages),
            "element_type": element_type,
            "section": current_section,
            "start_offset": start_offset,
            "end_offset": end_offset,
        }
        if paragraph_index is not None:
            metadata["paragraph_index"] = paragraph_index
        passage = Document(page_content=text, metadata=dict(metadata))
        passages.append(passage)
        current_offset = end_offset + len(PASSAGE_SEPARATOR)
    pr(
        {
            "passage_count": len(passages),
            "heading_count": sum(
                get_metadata(passage)["element_type"] in HEADING_TAGS
                for passage in passages
            ),
        },
        "ArticlePassages.extract_passages",
    )
    return passages
