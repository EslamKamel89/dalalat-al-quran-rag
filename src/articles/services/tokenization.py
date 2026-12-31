"""The article input contract for indexing, publication and diagnostics."""

from functools import partial

from src.articles.models.storage import SourceType
from src.ingestion.services.chunk_rules import ChunkRules


def article_chunk_rules(article_title: str, input_format_version: str) -> ChunkRules:
    # Bind the title once. Every trial range and stored chunk uses the same
    # format, even when the section changes within article 17.
    return ChunkRules(
        source_type=SourceType.ARTICLE,
        build_input=partial(
            build_embedding_input,
            article_title=article_title,
            input_format_version=input_format_version,
        ),
    )


def build_embedding_input(
    *,
    input_format_version: str,
    article_title: str,
    section: str | None,
    content: str,
) -> str:
    """Construct the deterministic text submitted for embedding."""
    if input_format_version != "v1":
        raise ValueError("Unsupported embedding input format")
    # For article_title="الصيام" and section=None, v1 adds only the title
    # and two newlines before content. Both count toward the input budget.
    prefix = f"عنوان المقال: {article_title}"

    if section:
        prefix += f"\nالقسم: {section}"

    return f"{prefix}\n\n{content}"
