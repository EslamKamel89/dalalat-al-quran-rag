"""Session-only diagnostics for saved retrievals."""

from datetime import UTC
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from src.core.diagnostics.debug import pr
from src.core.persistence.dependencies import SessionFactoryDep
from src.retrieval.models.history import RetrievalRecord
from src.retrieval.repositories.history import current_passages, read_history

router = APIRouter(prefix="/diagnostics/retrieval/history", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[2])
PRIVATE = {
    "Cache-Control": "no-store",
    "Vary": "HX-Request, HX-History-Restore-Request",
}


def page_number(request: Request) -> int:
    raw = request.query_params.get("page", "1")
    return max(int(raw), 1) if len(raw) <= 19 and raw.isdecimal() else 1


@router.get("")
async def retrieval_history(
    request: Request, sessions: SessionFactoryDep
) -> HTMLResponse:
    # A boosted click on page 2 replaces just the list. Browser history needs the shell.
    fragment = (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    )
    async with sessions() as db:
        history = await read_history(db, page_number(request))
    pr({"page": history.page, "rows": len(history.rows)}, "Retrieval.history")
    folder = "partials" if fragment else "screens"
    return templates.TemplateResponse(
        request=request,
        name=f"retrieval/templates/{folder}/history.html",
        context={"history": history, "utc": UTC},
        headers=PRIVATE,
    )


@router.get("/{record_id}")
async def retrieval_detail(
    request: Request,
    record_id: str,
    sessions: SessionFactoryDep,
) -> HTMLResponse:
    # Never bind an unbounded URL integer to PostgreSQL bigint.
    number = int(record_id) if len(record_id) <= 19 and record_id.isdecimal() else 0
    async with sessions() as db:
        record = await db.get(RetrievalRecord, number) if 0 < number < 2**63 else None
        if record is None:
            return HTMLResponse(
                "Retrieval not found.", status_code=404, headers=PRIVATE
            )
        passages = await current_passages(db, record.matches)
    pr({"record_id": number, "matches": len(record.matches)}, "Retrieval.detail")
    return templates.TemplateResponse(
        request=request,
        name="retrieval/templates/screens/history_detail.html",
        context={
            "record": record,
            "passages": passages,
            "page": page_number(request),
            "utc": UTC,
        },
        headers=PRIVATE,
    )
