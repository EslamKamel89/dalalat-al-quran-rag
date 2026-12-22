import mimetypes
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.dependencies.access import require_dashboard_access, require_management_access
from src.auth.routes.login import router as login_router
from src.auth.services.sessions import LoginBackend, login_store
from src.core.config.settings import Settings, get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory
from src.ingestion.routes.articles import router as article_ingestion_router
from src.ingestion.routes.dashboard import router as dashboard_router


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


def create_app():
    settings = get_settings()
    title = "App.create_app.startup"
    pr("started", title)
    try:
        app = FastAPI(
            title="Dalalat Al-Quran RAG",
            lifespan=lifespan,
            openapi_url=("/openapi.json" if settings.show_openapi else None),
        )

        # GET /login and its local stylesheet need no management credentials.
        # The slim image lacks the WOFF2 mapping for /static/fonts/*.woff2.
        mimetypes.add_type("font/woff2", ".woff2")
        assets = Path(__file__).parent / "static"
        app.mount("/static", StaticFiles(directory=assets), name="static")
        app.include_router(login_router)

        # GET /diagnostics/ingestion/jobs requires a browser session even with an API key.
        app.include_router(
            dashboard_router,
            dependencies=[Depends(require_dashboard_access)],
        )

        # POST /ingestion/articles/jobs/42/cancel checks access before locking job 42.
        app.include_router(
            article_ingestion_router,
            dependencies=[Depends(require_management_access)],
        )

        @app.get("/health")
        def health():
            return {"status": "ok"}

    except Exception as exc:
        pr({"status": "failed", "error_type": type(exc).__name__}, title)
        raise

    pr({"status": "success", "environment": settings.environment}, title)
    return app


app = create_app()
