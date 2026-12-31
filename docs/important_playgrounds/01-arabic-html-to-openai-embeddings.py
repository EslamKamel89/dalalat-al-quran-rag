# Clean a sample Arabic article, extract passages and split them into chunks
# using the active embedding configuration from PostgreSQL. Send the formatted
# chunks to OpenAI in one paid request and preview each vector's dimensions
# and first ten values. No articles, chunks or vectors are saved.

import asyncio

from src.articles.services.chunking import ArticleChunk, chunk_article
from src.articles.services.cleaning import clean_article_html
from src.ingestion.services.passages import extract_passages
from src.articles.services.tokenization import build_embedding_input
from src.core.config.settings import Settings, get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.services.ingestion import resolve_phases
from src.embeddings.clients.embeddings import EmbeddingResult, embedding_phase
from src.embeddings.repositories.embeddings import (
    EmbeddingConfiguration,
    resolve_embedding_configuration,
)


async def experiment_chunking(repetitions: int = 1) -> None:
    title = "دلالات الصبر في القرآن الكريم"
    body = "يتعلم الإنسان الصبر بالتدريب. " * repetitions

    html = (
        f"<h2>مفهوم الصبر</h2>"
        f"<p>{body}</p>"
        "<script>ignored()</script>"
        "<h2>أنواع الصبر</h2>"
        "<p>الصبر على الشدائد.</p>"
    )
    cleaned = clean_article_html(html)
    pr(cleaned.indexable, "Indexable")
    pr(cleaned.html, "Cleaned HTML preview")
    passages = extract_passages(cleaned.html)
    for index, passage in enumerate(passages):
        pr(
            {
                "content": passage.page_content[:100],
                "metadata": passage.metadata,
            },
            f"Passage {index}",
        )
    settings = get_settings()
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory.begin() as session:
            configuration = await resolve_embedding_configuration(
                session,
                selector=settings.active_embedding_model,
            )
    finally:
        await engine.dispose()

    pr(configuration, "Database embedding configuration")

    chunks: list[ArticleChunk] = chunk_article(
        configuration=configuration,
        passages=passages,
        article_title=title,
        settings=settings,
    )
    for chunk in chunks:
        pr(
            {
                "content": chunk.content[:100],
                "section": chunk.section,
                "tokens": chunk.token_count,
                "start": chunk.start_offset,
                "end": chunk.end_offset,
            },
            f"Chunk {chunk.chunk_index}",
        )
    pr(
        {
            "passages": len(passages),
            "chunks": len(chunks),
        },
        "Final comparison",
    )
    inputs = [
        build_embedding_input(
            input_format_version=configuration.input_format_version,
            article_title=title,
            section=chunk.section,
            content=chunk.content,
        )
        for chunk in chunks
    ]
    for index, input in enumerate(inputs):
        pr(input, f"Embeddings Input: {index + 1}")
    async with embedding_phase(settings, configuration) as embed_batch:
        results: list[EmbeddingResult] = await embed_batch(inputs)
    for result in results:
        pr(
            {
                "chunk_index": chunks[result.index].chunk_index,
                "dimensions": len(result.vector),
                "first_10_values": result.vector[:10],
            },
            "Real embedding",
        )


if __name__ == "__main__":
    asyncio.run(experiment_chunking(repetitions=1))
