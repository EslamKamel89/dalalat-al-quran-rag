from datetime import UTC
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.core.config.dependencies import SettingsDep
from src.core.config.settings import Settings
from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactory, SessionFactoryDep
from src.ingestion.models.jobs import IngestionMode, IngestionPhase
from src.ingestion.repositories.dashboard import PAGE_SIZE, page_numbers, read_job_page
from src.ingestion.repositories.dashboard_detail import read_job_detail
from src.ingestion.repositories.dashboard_items import read_job_items
from src.ingestion.routes.dashboard_params import (
    history_page_number,
    job_item_filters,
    positive_id,
)
from src.ingestion.services.ingestion import resolve_phases
from src.ingestion.services.job_actions import job_actions, recovery_eligibility
from src.ingestion.services.job_progress import job_progress, phase_indicators

router = APIRouter(prefix="/diagnostics/ingestion", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])


@router.get("/jobs", response_class=HTMLResponse)
async def jobs_page(
    request: Request,
    session_factory: SessionFactoryDep,
    page: str = "1",
) -> HTMLResponse:
    # 1. A bookmarked ?page=bad falls back to 1. The repository clamps large pages.
    number = history_page_number(page)
    # 2. Read active work independently so job 42 stays visible on history page 2.
    async with session_factory() as session:
        history = await read_job_page(session, number)
    pr({"page": history.page, "rows": len(history.rows)}, "Ingestion.jobs_page")

    # 3. Job 42 in embed_only skips the first three phases. Page 2 starts at row 21.
    # The picker and confirmation use the same plan as execution. For example,
    # plans["chunk_only"] includes synchronize, prepare and chunk.
    plans = {mode: resolve_phases(mode) for mode in IngestionMode}
    offset = (history.page - 1) * PAGE_SIZE
    return templates.TemplateResponse(
        request=request,
        name="ingestion/templates/screens/jobs.html",
        context={
            "history": history,
            "utc": UTC,
            "phases": phase_indicators(history.active.job) if history.active else (),
            "plans": plans,
            "offset": offset,
            "numbers": page_numbers(history.page, history.pages),
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
async def job_detail(
    job_id: str,
    request: Request,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> HTMLResponse:
    # A history restore needs the complete shell. A filter submission only
    # needs the detail body, with its newly selected items and totals.
    fragment = (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    )
    return await render_job_detail(
        job_id,
        request,
        session_factory,
        settings,
        fragment=fragment,
    )


@router.get("/jobs/{job_id}/progress", response_class=HTMLResponse)
async def job_progress_fragment(
    job_id: str,
    request: Request,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> HTMLResponse:
    # A final poll for job 42 renders its terminal state without another timer.
    return await render_job_detail(
        job_id,
        request,
        session_factory,
        settings,
        fragment=True,
    )


async def render_job_detail(
    job_id: str,
    request: Request,
    session_factory: SessionFactory,
    settings: Settings,
    fragment: bool,
) -> HTMLResponse:
    # 1. /jobs/42?page=2 always opens job 42, even if job 48 is now running.
    headers = {"Cache-Control": "no-store"}
    number = positive_id(job_id)
    filters = job_item_filters(request)
    async with session_factory() as session:
        # Keep job 42's checkpoint, item counts and current article data on
        # the same snapshot even if a worker commits between reads.
        await session.connection(
            execution_options={
                "isolation_level": "REPEATABLE READ",
                "postgresql_readonly": True,
            }
        )
        detail = await read_job_detail(session, number)
        if detail is None:
            return HTMLResponse("Job not found.", status_code=404, headers=headers)
        # 2. ?page=2&item_page=3 returns to history page 2 while showing
        # matching items 41–60 for the selected job.
        item_page = history_page_number(request.query_params.get("item_page", "1"))
        items = await read_job_items(session, detail.job, filters, item_page)

    # 3. Initial and timed reads render the same snapshot and applied filters.
    page = history_page_number(request.query_params.get("page", "1"))
    folder = "partials" if fragment else "screens"
    job = detail.job
    progress = job_progress(job)
    # At 10:01, job 42 can show Recover delivery. The POST repeats this
    # check under lock in case a worker claims it before confirmation.
    recovery = recovery_eligibility(job, settings, progress.refreshed_at)
    # 4. If job 42 fails between polls, show replacement instead of cancellation.
    # Each POST still checks the saved job before making any changes.
    actions = job_actions(job, detail.blocking_job_id)
    pr({"job_id": job.id}, "Ingestion.job_detail")
    return templates.TemplateResponse(
        request=request,
        name=f"ingestion/templates/{folder}/job_detail.html",
        context={
            "job": job,
            "model": detail.model,
            "inventory": detail.inventory,
            "processing": detail.processing,
            "items": items,
            "filters": filters,
            "phases": list(IngestionPhase),
            "utc": UTC,
            "page": page,
            "poll_seconds": settings.ingestion_dashboard_poll_seconds,
            "progress": progress,
            "recovery": recovery,
            "actions": actions,
            "cooldown_seconds": settings.ingestion_recovery_cooldown_seconds,
        },
        headers=headers,
    )
