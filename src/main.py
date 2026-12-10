from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from typing import Any, TypedDict

from fastapi import FastAPI

from src.core.config.settings import Settings, get_settings
from src.core.diagnostics.debug import pr


class AppState(TypedDict):
    settings: Settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[AppState]:
    state: AppState = {"settings": get_settings()}
    try:
        yield state
    finally:
        pass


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
