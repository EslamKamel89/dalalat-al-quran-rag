from dataclasses import dataclass

import nh3
from bs4 import BeautifulSoup

from src.core.diagnostics.debug import pr


@dataclass(frozen=True, slots=True)
class CleanedHTML:
    html: str
    indexable: bool


def _has_indexable_content(html: str) -> bool:
    """Return whether sanitized HTML contains letters or numbers."""
    soup = BeautifulSoup(html, "lxml")
    return any(character.isalnum() for text in soup.strings for character in text)


def clean_html(html: str | None, *, cleaner: nh3.Cleaner) -> CleanedHTML:
    """Sanitize source HTML and determine whether it contains indexable text."""

    # For html="<script>text</script><p>...</p>" only punctuation survives,
    # so indexable=False even though the original contained letters.
    original_html = html or ""

    cleaned_html = cleaner.clean(original_html)

    indexable = _has_indexable_content(cleaned_html)

    pr(
        {
            "original_length": len(original_html),
            "cleaned_length": len(cleaned_html),
            "indexable": indexable,
        },
        "Ingestion.clean_html",
    )

    return CleanedHTML(
        html=cleaned_html,
        indexable=indexable,
    )
