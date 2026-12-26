import mimetypes
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from fastmcp.utilities.lifespan import combine_lifespans
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.articles.routes.citations import router as citation_router
from src.articles.routes.dashboard import router as article_dashboard_router
from src.auth.dependencies.access import (
    require_dashboard_access,
    require_management_access,
)
from src.auth.routes.login import router as login_router
from src.auth.services.sessions import LoginBackend, login_store
from src.core.config.settings import Settings, get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory
from src.dashboard.routes.actions import router as actions_router
from src.ingestion.routes.articles import router as article_ingestion_router
from src.ingestion.routes.dashboard import router as dashboard_router
from src.public.routes.pages import router as public_router
from src.retrieval.routes.articles import router as retrieval_router
from src.retrieval.routes.history import router as history_router
from src.retrieval.routes.mcp import create_mcp_app


class AppState(TypedDict):
    settings: Settings
    login_backend: LoginBackend
    session_factory: async_sessionmaker[AsyncSession]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[AppState]:
    engine = None
    try:
        settings = get_settings()
        engine = create_database_engine(settings)
        session_factory = create_session_factory(engine)
        # One pool per API process. POST /login reuses it until shutdown.
        async with login_store(settings) as store:
            state: AppState = {
                "settings": settings,
                "session_factory": session_factory,
                "login_backend": LoginBackend(store, settings),
            }
            yield state
    finally:
        if engine:
            await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    title = "App.create_app.startup"
    pr("started", title)
    try:
        mcp_app = create_mcp_app(settings.public_origin)
        app = FastAPI(
            title="Dalalat Al-Quran RAG",
            lifespan=combine_lifespans(lifespan, mcp_app.lifespan),
            openapi_url=("/openapi.json" if settings.show_openapi else None),
        )

        # GET /login and its local stylesheet need no management credentials.
        # The slim image lacks the WOFF2 mapping for /static/fonts/*.woff2.
        mimetypes.add_type("font/woff2", ".woff2")
        assets = Path(__file__).parent / "static"
        # Templates read each file's timestamp at render time, including after a JS-only build.
        app.state.static_dir = assets
        app.mount("/static", StaticFiles(directory=assets), name="static")

        # Admin authentication — each route handles its own access checks.
        # GET /login displays the public login form and issues a CSRF token.
        # POST /login verifies the token and credentials, then creates a Redis session.
        # POST /logout requires a session and CSRF token, revokes the session and clears its cookies.
        app.include_router(login_router)

        # Ingestion dashboard — admin session cookie required.
        # GET /diagnostics/ingestion/jobs loads committed job history after login.
        app.include_router(
            dashboard_router,
            dependencies=[Depends(require_dashboard_access)],
        )

        # Article dashboard — read-only pages and HTMX fragments require an admin session cookie.
        # GET /diagnostics/articles lists, filters and paginates the local mirror.
        # GET /diagnostics/articles/{article_id} opens details and loads tabs via ?tab=.
        # Under /diagnostics/articles/{article_id}/generations/{generation_id}/chunks/{chunk_id}
        #   GET /input reconstructs the embedding input for the selected chunk.
        #   GET /vectors/{model_id} returns one stored vector on demand.
        app.include_router(
            article_dashboard_router,
            dependencies=[Depends(require_dashboard_access)],
        )

        # Article ingestion management — API secret or admin session with CSRF token.
        # POST /ingestion/articles creates and dispatches a job in the requested mode.
        # Under /ingestion/articles/jobs/{job_id}
        #   POST /replace starts a new job using the failed job's saved mode.
        #   POST /recover retries dispatch for the same eligible queued job.
        #   POST /cancel requests cancellation of the selected job.
        #   POST /repair closes an abandoned job after confirmed worker termination.
        app.include_router(
            article_ingestion_router,
            dependencies=[Depends(require_management_access)],
        )

        app.include_router(
            actions_router, dependencies=[Depends(require_dashboard_access)]
        )
        app.include_router(
            history_router, dependencies=[Depends(require_dashboard_access)]
        )
        app.include_router(public_router)
        app.include_router(citation_router)
        app.include_router(retrieval_router)
        app.mount("/mcp", mcp_app)

        @app.get("/health", response_model=None)
        def health() -> dict[str, str]:
            return {"status": "ok"}

    except Exception as exc:
        pr({"status": "failed", "error_type": type(exc).__name__}, title)
        raise

    pr({"status": "success", "environment": settings.environment}, title)
    return app


app = create_app()
