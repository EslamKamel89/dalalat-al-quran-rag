from datetime import UTC
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactoryDep
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.repositories.dashboard import PAGE_SIZE, read_job_page
from src.ingestion.services.ingestion import resolve_phases

router = APIRouter(prefix="/diagnostics/ingestion", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/jobs", response_class=HTMLResponse)
async def jobs_page(
    request: Request, session_factory: SessionFactoryDep, page: str = "1",
) -> HTMLResponse:
    # 1. A bookmarked ?page=bad falls back to 1. The repository clamps large pages.
    number = int(page) if len(page) <= 19 and page.isdecimal() else 1
    # 2. Read active work independently so job 42 stays visible on history page 2.
    async with session_factory() as session:
        history = await read_job_page(session, number)
    pr({"page": history.page, "rows": len(history.rows)}, "Ingestion.jobs_page")

    # 3. Job 42 in embed_only skips the first three phases. Page 2 starts at row 21.
    # The picker and confirmation use the same plan as execution. For example,
    # plans["chunk_only"] includes synchronize, prepare and chunk.
    plans = {mode: resolve_phases(mode) for mode in IngestionMode}
    requested = plans[history.active.job.mode] if history.active else ()
    offset = (history.page - 1) * PAGE_SIZE
    return templates.TemplateResponse(
        request=request,
        name="ingestion/templates/screens/jobs.html",
        context={
            "history": history,
            "utc": UTC,
            "phases": list(IngestionPhase),
            "requested": requested,
            "plans": plans,
            "offset": offset,
            "numbers": range(max(1, history.page - 2), min(history.pages, history.page + 2) + 1),
        },
        headers={"Cache-Control": "no-store"},
    )
