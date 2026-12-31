"""Connect the public article chunker to the shared token budget."""

from langchain_core.documents import Document

from src.articles.services.tokenization import article_chunk_rules
from src.core.config.settings import Settings
from src.embeddings.repositories.embeddings import EmbeddingConfiguration
from src.ingestion.services.chunking import (
    ResourceChunk as ArticleChunk,
    chunk_passages,
)


def chunk_article(
    *,
    configuration: EmbeddingConfiguration,
    passages: list[Document],
    article_title: str,
    settings: Settings,
) -> list[ArticleChunk]:
    return chunk_passages(
        configuration=configuration,
        passages=passages,
        rules=article_chunk_rules(article_title, configuration.input_format_version),
        chunk_size=settings.chunk_size_tokens,
        chunk_overlap=settings.chunk_overlap_tokens,
        debug=settings.pr_debug,
    )
