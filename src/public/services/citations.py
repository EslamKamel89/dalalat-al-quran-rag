"""Map a saved passage range to text nodes in the complete sanitized source."""

from bs4 import BeautifulSoup
from markupsafe import Markup

from src.ingestion.services.cleaning import CleanedHTML
from src.ingestion.services.passages import (
    HEADING_TAGS,
    PASSAGE_SEPARATOR,
    extract_passages,
)


def highlight_passage(
    cleaned: CleanedHTML,
    start: int | None,
    end: int | None,
    content: str,
    *,
    heading_tags: frozenset[str] = HEADING_TAGS,
) -> Markup | None:
    if not cleaned.indexable or start is None or end is None:
        return None
    passages = extract_passages(cleaned.html, heading_tags=heading_tags)
    text = PASSAGE_SEPARATOR.join(p.page_content for p in passages)
    if (
        not 0 <= start < end <= len(text)
        or text[start:end] != content
        or not content.strip()
    ):
        return None

    # Extraction changes whitespace only. For "نور  الحق" normalized to "نور الحق",
    # start=4 selects the fourth non-space character, even across a <strong> boundary.
    first = len("".join(text[:start].split()))
    stop = first + len("".join(content.split()))
    soup = BeautifulSoup(cleaned.html, "lxml")
    root = soup.body or soup
    if "".join(root.get_text().split()) != "".join(text.split()):
        return None

    offset = 0
    for node in list(root.strings):
        positions = [i for i, char in enumerate(node) if not char.isspace()]
        following = offset + len(positions)
        if positions and following > first:
            # Split only this text node. Its parent tags and adjacent text stay in place.
            left = positions[max(first - offset, 0)]
            right = positions[min(stop, following) - offset - 1] + 1
            mark = soup.new_tag("span", attrs={"class": "cited-passage"})
            mark.string = node[left:right]
            node.replace_with(node[:left], mark, node[right:])
        offset = following
        if offset >= stop:
            break
    return Markup(root.decode_contents())
