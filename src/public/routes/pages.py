"""Public entry points for the landing page and static search demonstration."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/")
async def landing(request: Request) -> HTMLResponse:
    # Both visitors and signed-in operators start at / and can follow the jobs link.
    return templates.TemplateResponse(request=request, name="public/templates/screens/landing.html")


@router.get("/search")
async def search_preview(request: Request) -> HTMLResponse:
    # The tab supplies the question locally. GET /search renders only sample passages.
    return templates.TemplateResponse(request=request, name="retrieval/templates/screens/search.html")


@router.get("/preview/article")
async def reader_preview(request: Request) -> HTMLResponse:
    # /preview/article#chunk-2 selects the second passage entirely in the browser.
    return templates.TemplateResponse(request=request, name="articles/templates/screens/reader_preview.html")
