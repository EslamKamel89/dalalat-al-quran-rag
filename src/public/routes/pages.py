"""Public entry points for the landing page and live article search."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.core.config.dependencies import SettingsDep
from src.core.persistence.dependencies import SessionFactoryDep
from src.retrieval.services.context import ArticleEvidence, retrieve_articles
from src.retrieval.services.search import MAX_QUESTION_CHARS, InvalidQuestion

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/")
async def landing(request: Request) -> HTMLResponse:
    # Both visitors and signed-in operators start at / and can follow the jobs link.
    return templates.TemplateResponse(
        request=request,
        name="public/templates/screens/landing.html",
        context={"max_chars": MAX_QUESTION_CHARS},
    )


@router.get("/search")
async def search_page(request: Request) -> HTMLResponse:
    # Opening or restoring the page never embeds a question.
    return templates.TemplateResponse(
        request=request,
        name="retrieval/templates/screens/search.html",
        context={"max_chars": MAX_QUESTION_CHARS},
    )


@router.get("/preview/article")
async def reader_preview(request: Request) -> HTMLResponse:
    # /preview/article#chunk-2 selects the second passage entirely in the browser.
    return templates.TemplateResponse(
        request=request,
        name="articles/templates/screens/reader_preview.html",
        context={"preview": True},
    )


@router.post("/search")
async def search_results(
    request: Request,
    settings: SettingsDep,
    sessions: SessionFactoryDep,
    question: Annotated[str, Form()] = "",
) -> HTMLResponse:
    # Only a submitted question creates a public record. GETs and card clicks do not.
    headers = {"Cache-Control": "no-store"}
    try:
        rows: list[ArticleEvidence] = await retrieve_articles(
            question,
            channel="public",
            settings=settings,
            sessions=sessions,
        )
    except InvalidQuestion:
        return HTMLResponse(status_code=422, headers=headers)
    except Exception:
        return HTMLResponse(status_code=503, headers=headers)

    # Article IDs [17, 17, 21] give three ordered cards from two articles.
    return templates.TemplateResponse(
        request=request,
        name="retrieval/templates/partials/results.html",
        context={
            "question": question,
            "rows": rows,
            "article_count": len({row.article_id for row in rows}),
        },
        headers=headers,
    )
