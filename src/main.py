from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from typing import Any, TypedDict

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlmodel.ext.asyncio.session import AsyncSession

from src.core.config.settings import Settings, get_settings
from src.core.diagnostics.debug import pr
from src.core.persistence.database import create_database_engine, create_session_factory


class AppState(TypedDict):
    settings: Settings
    session_factory: async_sessionmaker[AsyncSession]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[AppState]:
    engine = None
    try:
        settings = get_settings()
        engine = create_database_engine(settings)
        session_factory = create_session_factory(engine)
        state: AppState = {"settings": settings, "session_factory": session_factory}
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

        @app.get("/health")
        def health():
            return {"status": "ok"}

    except Exception as exc:
        pr({"status": "failed", "error_type": type(exc).__name__}, title)
        raise

    pr({"status": "success", "environment": settings.environment}, title)
    return app


app = create_app()
