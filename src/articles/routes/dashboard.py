from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.articles.schemas.dashboard import (
    ArticleFilters,
    ChunkPage,
    ContentPanel,
    GenerationPage,
    HistoryPage,
)
from src.articles.models.storage import ArticleIndexingStatus
from src.articles.repositories.dashboard import (
    read_article_detail,
    read_article_history,
    read_article_page,
)
from src.articles.repositories.dashboard_indexing import (
    read_index_page,
    read_input_source,
    read_vector,
)
from src.articles.services.inspection import inspect_content, inspect_embedding_input
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactoryDep
from src.embeddings.repositories.embeddings import resolve_embedding_configuration

router = APIRouter(prefix="/diagnostics/articles", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


def list_parameters(
    page: str = "1",
    q: str = "",
    status: str = "",
    deleted: str = "",
    active: str = "",
) -> tuple[int, ArticleFilters]:
    # Keep page as text so ?page=bad falls back to page 1 instead of a 422.
    number = int(page) if page.isdecimal() and len(page) <= 19 else 1
    filters: ArticleFilters = {}
    if status in {state.value for state in ArticleIndexingStatus}:
        filters["status"] = ArticleIndexingStatus(status)
    if deleted in ("yes", "no"):
        filters["deleted"] = "yes" if deleted == "yes" else "no"
    if active in ("yes", "no"):
        filters["active"] = "yes" if active == "yes" else "no"
    if search := q.strip():
        filters["q"] = search
    return max(1, number), filters


ListParametersDep = Annotated[tuple[int, ArticleFilters], Depends(list_parameters)]


@router.get("", response_class=HTMLResponse)
async def articles_page(
    request: Request,
    session_factory: SessionFactoryDep,
    parameters: ListParametersDep,
) -> HTMLResponse:
    page, filters = parameters
    async with session_factory() as session:
        context = await read_article_page(session, page, filters)
    view = (
        "partials/article_list.html"
        if is_fragment(request)
        else "screens/articles.html"
    )
    pr({"page": context["page"], "rows": len(context["rows"])}, "Articles.dashboard")
    return templates.TemplateResponse(
        request=request,
        name=f"articles/templates/{view}",
        context={**context, "filters": filters},
        headers={
            "Cache-Control": "no-store",
            "Vary": "HX-Request, HX-History-Restore-Request",
        },
    )


@router.get("/{article_id:int}", response_class=HTMLResponse)
async def article_detail(
    article_id: int,
    request: Request,
    session_factory: SessionFactoryDep,
    parameters: ListParametersDep,
) -> HTMLResponse:
    tab = request.query_params.get("tab", "overview")
    if tab not in {
        "generations",
        "overview",
        "original",
        "cleaned",
        "comparison",
        "passages",
        "history",
    }:
        raise HTTPException(404, "Section unavailable")
    content: HistoryPage | GenerationPage | ChunkPage | ContentPanel | None = None
    async with session_factory() as session:
        article = await read_article_detail(session, article_id, tab)
        if article is None:
            raise HTTPException(404, "Article not found")
        if tab == "history":
            # /42?tab=history&part=2&page=4 keeps list page 4 for the return link.
            content = await read_article_history(
                session,
                article_id,
                article["upstream_id"],
                index_parameter(request, "part") or 1,
            )
            if content is None:
                raise HTTPException(404, "Ingestion history page not found")
        elif tab == "generations":
            # Version 73 on versions page 2 can have its own chunk page 3.
            generation = index_parameter(request, "generation")
            part = index_parameter(request, "part") or 1
            content = await read_index_page(session, article_id, generation, part)
            if content is None:
                raise HTTPException(404, "Indexing data not found")

            content["versions_page"] = (
                (index_parameter(request, "versions_page") or 1) if generation else part
            )

    if content is None:
        content = inspect_content(article, tab)
    # From /42?q=تفسير&page=2&tab=original keep only q and page for the list.
    page, filters = parameters
    view = (
        "partials/article_panel.html"
        if is_fragment(request)
        else "screens/article_detail.html"
    )
    pr({"article_id": article_id, "tab": tab}, "Articles.detail")
    return templates.TemplateResponse(
        request=request,
        name=f"articles/templates/{view}",
        context={
            "article": article,
            "tab": tab,
            "params": {**filters, "page": page},
            **content,
        },
        headers={
            "Cache-Control": "no-store",
            "Vary": "HX-Request, HX-History-Restore-Request",
        },
    )


def index_parameter(request: Request, key: str) -> int | None:
    value = request.query_params.get(key)
    if value is None:
        return None
    if not value.isdecimal() or len(value) > 19 or not 0 < int(value) < 2**63:
        raise HTTPException(404, "Invalid ID")
    return int(value)


@router.get(
    "/{article_id:int}/generations/{generation_id:int}/chunks/{chunk_id:int}/input",
    response_class=HTMLResponse,
)
async def article_embedding_input(
    article_id: int,
    generation_id: int,
    chunk_id: int,
    request: Request,
    session_factory: SessionFactoryDep,
) -> HTMLResponse:
    # Chunk 91 in version 73 uses that version's pin, even if the active model changed.
    async with session_factory() as session:
        source = await read_input_source(session, article_id, generation_id, chunk_id)
        if source is None:
            raise HTTPException(404, "Chunk not found")
        config = None
        if source["embedding_model_id"] is not None:
            try:
                config = await resolve_embedding_configuration(
                    session, model_id=source["embedding_model_id"]
                )
            except (LookupError, ValueError):
                # Older registry rows may predate the supported input format.
                pass
    context = (
        {**inspect_embedding_input(source, config)} if config else {"config": None}
    )
    pr(
        {"chunk_id": chunk_id, "supported": config is not None},
        "Articles.embedding_input",
    )
    return templates.TemplateResponse(
        request=request,
        name="articles/templates/partials/embedding_input.html",
        context=context,
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/{article_id:int}/generations/{generation_id:int}/chunks/{chunk_id:int}/vectors/{model_id:int}",
    response_class=HTMLResponse,
)
async def article_vector(
    article_id: int,
    generation_id: int,
    chunk_id: int,
    model_id: int,
    request: Request,
    session_factory: SessionFactoryDep,
) -> HTMLResponse:
    # Chunk 91 can have several vectors. Request only the row for model 2.
    async with session_factory() as session:
        vector = await read_vector(
            session, article_id, generation_id, chunk_id, model_id
        )
    if vector is None:
        raise HTTPException(404, "Vector not found")
    pr({"chunk_id": chunk_id, "model_id": model_id}, "Articles.vector")
    return templates.TemplateResponse(
        request=request,
        name="articles/templates/partials/article_vector.html",
        context={"vector": vector},
        headers={"Cache-Control": "no-store"},
    )


def is_fragment(request: Request) -> bool:
    # HTMX history misses need the complete page since private snapshots are disabled.
    return (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    )
