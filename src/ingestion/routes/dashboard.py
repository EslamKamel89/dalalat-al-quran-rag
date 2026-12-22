from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter(prefix="/diagnostics/ingestion", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request) -> HTMLResponse:
    # After login, GET /jobs renders the shell without querying job history.
    return templates.TemplateResponse(
        request=request,
        name="ingestion/templates/screens/jobs.html",
        headers={"Cache-Control": "no-store"},
    )
