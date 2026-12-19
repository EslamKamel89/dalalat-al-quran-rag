from dataclasses import dataclass

import nh3
from bs4 import BeautifulSoup

from src.core.diagnostics.debug import pr

_ALLOWED_TAGS = {
    # Document structure
    "p",
    "div",
    "br",
    "hr",
    "blockquote",
    # Headings
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    # Lists
    "ol",
    "ul",
    "li",
    # Semantic and inline formatting
    "strong",
    "b",
    "em",
    "i",
    "u",
    "sub",
    "sup",
    # Tables
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "caption",
    # Preformatted content
    "pre",
    "code",
}

_ALLOWED_ATTRIBUTES = {
    "*": {"dir", "lang"},
}

_REMOVE_WITH_CONTENT = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "svg",
    "math",
    "template",
    "noscript",
}

_HTML_CLEANER = nh3.Cleaner(
    tags=_ALLOWED_TAGS,
    attributes=_ALLOWED_ATTRIBUTES,
    clean_content_tags=_REMOVE_WITH_CONTENT,
    strip_comments=True,
)


@dataclass(frozen=True, slots=True)
class CleanArticle:
    html: str
    indexable: bool


def _has_indexable_content(html: str) -> bool:
    """Return whether sanitized HTML contains letters or numbers."""
    soup = BeautifulSoup(html, "lxml")
    return any(character.isalnum() for text in soup.strings for character in text)


def clean_article_html(description: str | None) -> CleanArticle:
    """Sanitize article HTML and determine whether it contains indexable text."""

    original_html = description or ""

    cleaned_html = _HTML_CLEANER.clean(original_html)

    indexable = _has_indexable_content(cleaned_html)

    pr(
        {
            "original_length": len(original_html),
            "cleaned_length": len(cleaned_html),
            "indexable": indexable,
        },
        "ArticleCleaning.clean_article_html",
    )

    return CleanArticle(
        html=cleaned_html,
        indexable=indexable,
    )
