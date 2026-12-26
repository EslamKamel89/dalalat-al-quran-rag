"""Session-protected dashboard actions."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.core.persistence.dependencies import SessionFactoryDep
from src.ingestion.models.jobs import IngestionMode
from src.ingestion.repositories.jobs import active_article_job_id
from src.ingestion.services.ingestion import resolve_phases

router = APIRouter(prefix="/diagnostics", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/actions", response_class=HTMLResponse)
async def actions_page(
    request: Request, session_factory: SessionFactoryDep
) -> HTMLResponse:
    # Job 42 disables start and both resets. Each POST rechecks under lock.
    async with session_factory() as session:
        active = await active_article_job_id(session)
    return templates.TemplateResponse(
        request=request,
        name="dashboard/templates/screens/actions.html",
        context={
            "active_job_id": active,
            "plans": {mode: resolve_phases(mode) for mode in IngestionMode},
        },
        headers={"Cache-Control": "no-store"},
    )
