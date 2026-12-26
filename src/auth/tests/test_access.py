from unittest.mock import patch

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from src.auth.tests.test_login import credentials
from src.core.config.settings import Settings
from src.ingestion.models.jobs import IngestionMode
from src.ingestion.routes import articles, job_control
from src.ingestion.services import publication
from src.main import create_app


@pytest.fixture(params=["development", "production"])
def client(request):
    settings = Settings(
        _env_file=None,
        environment=request.param,
        authorization_secret="test-only",
        ADMIN_EMAIL="admin@example.com",
        ADMIN_PASSWORD_HASH=PasswordHasher(memory_cost=1024).hash("example"),
        SESSION_TTL_SECONDS=600,
        login_max_attempts=5,
        login_window_seconds=60,
    )
    with patch("src.main.get_settings", return_value=settings):
        with TestClient(create_app(), base_url="https://testserver") as browser:
            yield browser


def test_public_routes(client):
    # Stand-ins for future citation and context routes use no private dependency.
    @client.app.get("/test/citation")
    @client.app.post("/test/context")
    def public():
        return {"ok": True}

    backend = client.app_state["login_backend"]
    with patch.object(backend, "session_exists") as lookup:
        for stale_cookie in (False, True):
            if stale_cookie:
                client.cookies.set("admin_session", "expired")
            assert client.get("/test/citation").json() == {"ok": True}
            assert client.post("/test/context").json() == {"ok": True}
        lookup.assert_not_awaited()


@pytest.mark.parametrize("method", ["header", "session"])
def test_management_access(client, method):
    settings = client.app_state["settings"]
    backend = client.app_state["login_backend"]
    if method == "header":
        # Postman can manage jobs even with browser login disabled.
        settings.admin_password_hash = None
        assert client.get("/login").status_code == 503
        headers = {"Authorization": "test-only"}
    else:
        settings.authorization_secret = None
        with (
            patch.object(backend, "available", return_value=True),
            patch.object(backend, "allow_attempt", return_value=True),
            patch.object(backend, "create_session"),
        ):
            result = client.post(
                "/login", data=credentials(client), follow_redirects=False
            )
            assert result.status_code == 303
        headers = {"X-CSRF-Token": client.cookies["admin_csrf"]}

    root = "/ingestion/articles"
    with (
        patch.object(backend, "session_exists", return_value=True) as lookup,
        patch.object(
            articles, "failed_article_mode", return_value=IngestionMode.FULL
        ) as failed,
        patch.object(publication, "start_ingestion_job", side_effect=[42, 43]) as admit,
        patch.object(articles, "reserve_article_recovery", return_value=2) as recover,
        patch.object(
            job_control, "request_article_cancellation", return_value="cancelled"
        ) as cancel,
        patch.object(
            job_control, "repair_article_job", return_value="failed"
        ) as repair,
        patch.object(publication, "dispatch_article_ingestion") as publish,
        patch.object(publication, "record_dispatch_outcome") as record,
    ):

        def submit(auth):
            return [
                client.post(root, json={"mode": "sync_only"}, headers=auth).status_code,
                client.post(root + "/jobs/42/recover", headers=auth).status_code,
                client.post(root + "/jobs/42/cancel", headers=auth).status_code,
                client.post(root + "/jobs/41/replace", headers=auth).status_code,
                client.post(
                    root + "/jobs/40/repair",
                    json={"worker_stopped": True},
                    headers=auth,
                ).status_code,
            ]

        if method == "header":
            assert submit({}) == [401] * 5
        else:
            assert submit({"X-CSRF-Token": "wrong"}) == [403] * 5
            lookup.return_value = False
            assert submit(headers) == [401] * 5
            lookup.side_effect = OSError()
            assert submit(headers) == [503] * 5
            lookup.side_effect = None
            lookup.return_value = True

        for operation in (failed, admit, recover, cancel, repair, publish, record):
            operation.assert_not_called()

        # Job 42 publishes once on admission and once on recovery. Cancel and repair never publish.
        assert submit(headers) == [202] * 4 + [200]
        failed.assert_awaited_once()
        assert admit.await_count == 2
        recover.assert_awaited_once()
        cancel.assert_awaited_once()
        repair.assert_awaited_once()
        assert publish.await_count == record.await_count == 3
        assert publish.await_args_list[-1].args == (43,)
        if method == "header":
            lookup.assert_not_called()
