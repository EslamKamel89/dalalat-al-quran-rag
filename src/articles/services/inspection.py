"""Read-only article views. Never replace persisted ingestion output."""

from typing import Literal

import nh3
from markupsafe import Markup
from pygments.lexers import HtmlLexer
from pygments.token import Comment, Name, String

from src.articles.schemas.dashboard import (
    ArticleDetail,
    ContentPanel,
    EmbeddingPreview,
    HtmlVersion,
    InputSource,
)
from src.ingestion.services.passages import extract_passages
from src.articles.services.tokenization import build_embedding_input
from src.ingestion.services.tokenization import count_tokens
from src.embeddings.repositories.embeddings import EmbeddingConfiguration

# Keep image descriptions but omit every fetch attribute, including src and srcset.
_DISPLAY = nh3.Cleaner(
    tags=set(
        "p div span br hr blockquote h1 h2 h3 h4 h5 h6 ol ul li strong b em i u "
        "sub sup table thead tbody tfoot tr th td caption pre code a img".split()
    ),
    attributes={
        "a": {"href"},
        "img": {"alt"},
        "td": {"colspan", "rowspan"},
        "th": {"colspan", "rowspan"},
    },
    clean_content_tags=set(
        "script style iframe object embed svg math template noscript".split()
    ),
    url_schemes={"https", "http"},
    url_relative="deny",
)
_LEXER = HtmlLexer(scriptcontent=False, stylecontent=False)


def inspect_content(article: ArticleDetail, tab: str) -> ContentPanel:
    if tab == "passages":
        html = article["cleaned"]
        return {"passages": extract_passages(html) if html else []}
    if tab not in {"original", "cleaned", "comparison"}:
        return {}

    original, cleaned = article["original_length"], article["cleaned_length"]
    # 100 original characters and 75 cleaned yield a change of -25 and a 25% reduction.
    change = (
        cleaned - original if original is not None and cleaned is not None else None
    )
    reduction = -100 * change / original if original and change is not None else None
    versions: list[HtmlVersion] = []
    key: Literal["original", "cleaned"]
    for key, label in (("original", "Original HTML"), ("cleaned", "Cleaned HTML")):
        if key not in article:
            continue
        source = article[key]
        versions.append(
            {
                "key": key,
                "label": label,
                "source": source,
                "preview": Markup(_DISPLAY.clean(source)) if source else "",
                "lines": source_lines(source) if source else [],
            }
        )
    return {"versions": versions, "change": change, "reduction": reduction}


def source_lines(source: str) -> list[list[tuple[str, str]]]:
    # A two-line comment needs a span on each line. Jinja escapes every token.
    # Normalize line endings only for display. Copy uses the untouched source.
    lines: list[list[tuple[str, str]]] = [[]]
    for _, token, text in _LEXER.get_tokens_unprocessed(
        source.replace("\r\n", "\n").replace("\r", "\n")
    ):
        kind = ""
        if token in Name.Tag:
            kind = "tag"
        elif token in Name.Attribute:
            kind = "attribute"
        elif token in String:
            kind = "value"
        elif token in Comment:
            kind = "comment"
        for index, part in enumerate(text.split("\n")):
            if index:
                lines.append([])
            if part:
                lines[-1].append((kind, part))
    return lines


def inspect_embedding_input(
    source: InputSource, config: EmbeddingConfiguration
) -> EmbeddingPreview:
    content = source["content"]
    text = build_embedding_input(
        input_format_version=config.input_format_version,
        article_title=source["name"],
        section=source["section"],
        content=content,
    )
    # For title الصيام and no section, prefix includes the title line and both newlines.
    # Count the complete input directly because token boundaries may cross the prefix.
    total = count_tokens(text, encoding=config.encoding)
    return {
        "config": config,
        "text": text,
        "prefix": text.removesuffix(content),
        "content": content,
        "content_tokens": count_tokens(content, encoding=config.encoding),
        "total": total,
        "stored": source["token_count"],
        "same_snapshot": (
            # Three absent version timestamps cannot confirm a historical title.
            source["source_version_at"] is not None
            and source["source_ingested_at"] == source["last_ingestion_time"]
            and source["source_version_at"]
            == source["chunk_version"]
            == source["updated_at"]
        ),
    }
