"""Article-specific HTML allowlist used by ingestion and public readers."""

import nh3

from src.ingestion.services.cleaning import CleanedHTML, clean_html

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


def clean_article_html(description: str | None) -> CleanedHTML:
    return clean_html(description, cleaner=_HTML_CLEANER)
