"""Public article citations, independent of dashboard sessions."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import AnyHttpUrl
from sqlmodel import col, select
from sqlmodel.sql.expression import Select

from src.articles.models.storage import (
    Article,
    DocumentChunk,
    DocumentGeneration,
    DocumentGenerationStatus,
    SourceType,
)
from src.articles.services.citations import highlight_passage
from src.articles.services.cleaning import clean_article_html
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactoryDep

router = APIRouter(prefix="/articles", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/{upstream_id}")
async def article_citation(
    request: Request,
    upstream_id: str,
    session_factory: SessionFactoryDep,
) -> HTMLResponse:
    # 1. /articles/64 selects upstream_id=64, even when the local Article.id is 17.
    number = citation_id(upstream_id)
    row = None
    if number:
        async with session_factory() as session:
            query = select(
                Article.name, Article.deleted_at, Article.cleaned_html
            ).where(col(Article.upstream_id) == number)
            row = (await session.exec(query)).one_or_none()

    # 2. A removed article must never expose its old title or body.
    status, title, body = 404, "المقال غير متاح", ""
    if row is not None:
        name, deleted_at, cleaned_html = row
        if deleted_at is not None:
            status, title = 410, "أُزيل هذا المقال"
        elif cleaned_html:
            # Only the sanitized mirror is eligible. Never fall back to raw description.
            cleaned = clean_article_html(cleaned_html)
            if cleaned.indexable:
                status, title, body = 200, name, cleaned.html

    # 3. The full article has no selected passage, even if the URL has a preview hash.
    return render_reader(request, status, title, body)


CitationRow = tuple[
    str,
    datetime | None,
    str | None,
    int | None,
    DocumentGenerationStatus,
    int | None,
    int | None,
    str,
]


@router.get("/{upstream_id}/generations/{generation_id}/chunks/{chunk_id}")
async def chunk_citation(
    request: Request,
    upstream_id: str,
    generation_id: str,
    chunk_id: str,
    session_factory: SessionFactoryDep,
) -> HTMLResponse:
    # 1. IOQS 64 maps to local article 17. Both generation 73 and chunk 91 must belong to 17.
    upstream: int = citation_id(upstream_id)
    build: int = citation_id(generation_id)
    key: int = citation_id(chunk_id)
    unavailable = "المقطع غير متاح"
    if not (upstream and build and key):
        return render_reader(request, 404, unavailable)

    query = (
        Select[*CitationRow](
            col(Article.name),
            col(Article.deleted_at),
            col(Article.cleaned_html),
            col(Article.active_generation_id),
            col(DocumentGeneration.status),
            col(DocumentChunk.start_offset),
            col(DocumentChunk.end_offset),
            col(DocumentChunk.content),
        )
        .select_from(Article)
        .join(
            DocumentGeneration,
            col(DocumentGeneration.source_id) == Article.id,
        )
        .join(
            DocumentChunk,
            col(DocumentChunk.generation_id) == DocumentGeneration.id,
        )
        .where(
            col(Article.upstream_id) == upstream,
            col(DocumentGeneration.id) == build,
            col(DocumentGeneration.source_type) == SourceType.ARTICLE,
            col(DocumentChunk.id) == key,
            col(DocumentChunk.source_type) == SourceType.ARTICLE,
            col(DocumentChunk.source_id) == Article.id,
        )
    )
    async with session_factory() as session:
        row: CitationRow | None = (await session.exec(query)).one_or_none()
    if row is None:
        return render_reader(request, 404, unavailable)

    # 2. If generation 74 replaced 73, never substitute its chunk at the same index.
    name, deleted, html, active, status, start, end, content = row
    if deleted is not None:
        return render_reader(request, 410, "أُزيل هذا المقال")
    if status == DocumentGenerationStatus.RETIRED or (
        active is not None and active != build
    ):
        return render_reader(request, 410, "هذا المقطع من نسخة سابقة للمقال")
    # After Chunk, build 73 has saved passages but no active pointer until Embed.
    expected = (
        DocumentGenerationStatus.BUILDING
        if active is None
        else DocumentGenerationStatus.COMPLETE
    )
    if status != expected or not html:
        return render_reader(request, 404, unavailable)

    # 3. Chunk 91 must still match its exact range before the reader can display it.
    body = highlight_passage(html, start, end, content)
    if not body:
        return render_reader(request, 404, unavailable)
    return render_reader(request, 200, name, body, selected=True)


def citation_id(raw: str) -> int:
    number = int(raw) if len(raw) <= 19 and raw.isdecimal() else 0
    return number if 0 < number < 2**63 else 0


def render_reader(
    request: Request,
    status: int,
    title: str,
    body: str = "",
    *,
    selected: bool = False,
) -> HTMLResponse:
    pr({"status": status, "selected": selected}, "Articles.citation")
    return templates.TemplateResponse(
        request=request,
        name="articles/templates/screens/reader_preview.html",
        context={"article_title": title, "article_html": body, "selected": selected},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


@dataclass(frozen=True, slots=True)
class CitationURLs:
    article_url: str
    chunk_url: str


def citation_urls(
    settings: Settings,
    *,
    upstream_id: int,
    generation_id: int,
    chunk_id: int,
) -> CitationURLs:
    """Build public links for one resolved passage without an incoming request."""
    # 1. Use APP_PUBLIC_ORIGIN even when the API runs behind an internal proxy.
    try:
        origin = AnyHttpUrl(settings.public_origin)
    except ValueError:
        raise ValueError("Invalid APP_PUBLIC_ORIGIN") from None
    if (
        not settings.public_origin.startswith(("https://", "http://"))
        or origin.username
        or origin.password
        or origin.path != "/"
        or origin.query is not None
        or origin.fragment is not None
    ):
        raise ValueError("Invalid APP_PUBLIC_ORIGIN")
    for value in (upstream_id, generation_id, chunk_id):
        if type(value) is not int or not 0 < value < 2**63:
            raise ValueError("Invalid citation ID")

    # 2. IOQS 64 uses /articles/64 even when the mirror assigned local ID 17.
    article = router.url_path_for("article_citation", upstream_id=upstream_id)
    chunk = router.url_path_for(
        "chunk_citation",
        upstream_id=upstream_id,
        generation_id=generation_id,
        chunk_id=chunk_id,
    )

    # 3. Both links share the same origin. Only the passage names build 73 and chunk 91.
    base = str(origin).removesuffix("/")
    return CitationURLs(article_url=base + article, chunk_url=base + chunk)
