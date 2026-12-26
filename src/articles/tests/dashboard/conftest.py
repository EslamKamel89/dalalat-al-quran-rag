from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from src.auth.dependencies.sessions import get_login_backend
from src.core.config.dependencies import get_request_settings
from src.core.persistence.dependencies import get_session_factory
from src.ingestion.tests.storage.database import (
    database,
    postgres_settings,
)  # noqa: F401
from src.main import create_app


@pytest.fixture
def dashboard(database, postgres_settings):
    run, sessions = database
    app = create_app()
    backend = AsyncMock()
    backend.session_exists.return_value = True
    settings = postgres_settings.model_copy(
        update={
            "public_origin": "http://test",
            "authorization_secret": SecretStr("test-only"),
        }
    )
    app.dependency_overrides[get_request_settings] = lambda: settings
    app.dependency_overrides[get_login_backend] = lambda: backend
    app.dependency_overrides[get_session_factory] = lambda: sessions
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )
    client.cookies.set("admin_session", "example")
    try:
        yield run, sessions, client, backend
    finally:
        run(client.aclose())
