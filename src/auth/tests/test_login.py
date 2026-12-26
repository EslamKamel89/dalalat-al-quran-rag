import re
from unittest.mock import AsyncMock, patch

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from src.auth.dependencies.sessions import get_login_backend
from src.auth.routes.login import JOBS
from src.core.config.settings import Settings
from src.main import create_app


@pytest.fixture
def browser():
    settings = Settings(
        _env_file=None,
        environment="production",
        public_origin="https://dashboard.example.com",
        authorization_secret="test-only",
        ADMIN_EMAIL="admin@example.com",
        SESSION_TTL_SECONDS=600,
        ADMIN_PASSWORD_HASH=PasswordHasher(memory_cost=1024).hash("example"),
    )
    backend = AsyncMock()
    backend.allow_attempt.return_value = True
    with patch("src.main.get_settings", return_value=settings):
        with TestClient(
            create_app(), base_url="https://testserver", follow_redirects=False
        ) as client:
            client.app.dependency_overrides[get_login_backend] = lambda: backend
            yield client, backend


def test_public_styles_and_fonts(browser):
    from urllib.parse import urljoin

    client, _ = browser
    css = client.get("/static/css/app.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    # The browser resolves ../fonts/ relative to /static/css/app.css.
    for weight in (400, 700):
        path = f"../fonts/tajawal-arabic-{weight}-normal.woff2"
        assert path in css.text
        font = client.get(urljoin(str(css.url), path))
        assert font.status_code == 200 and font.content.startswith(b"wOF2")
        assert font.headers["content-type"] == "font/woff2"


def credentials(client):
    page = client.get("/login")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert 'lang="en"' in page.text and 'dir="ltr"' in page.text
    assert all(
        label in page.text
        for label in ("Log in", "Email", "Password", "Skip to content")
    )
    assert "/static/css/app.css" in page.text
    token = re.search('name="csrf_token" value="([^"]+)"', page.text)[1]
    return dict(csrf_token=token, email="admin@example.com", password="example")


@pytest.mark.parametrize(
    "target", [JOBS + "/42", "//outside.invalid", "/login", "/ingestion/articles"]
)
def test_session(browser, target):
    client, backend = browser
    result = client.post(
        "/login",
        data={**credentials(client), "next": target},
        headers={"Origin": "https://dashboard.example.com"},
    )
    assert result.status_code == 303
    assert result.headers["location"] == (target if target == JOBS + "/42" else JOBS)
    backend.create_session.assert_awaited_once_with(
        client.cookies["admin_session"], 600
    )
    cookie = next(
        c
        for c in result.headers.get_list("set-cookie")
        if c.startswith("admin_session=")
    )
    assert all(
        flag in cookie
        for flag in ("Secure", "HttpOnly", "SameSite=strict", "Max-Age=600", "Path=/")
    )
    assert "Domain=" not in cookie and "login_csrf" not in client.cookies


@pytest.mark.parametrize(
    "field, status", [("csrf_token", 403), ("email", 401), ("password", 401)]
)
def test_missing_login_field(browser, field, status):
    client, backend = browser
    data = credentials(client)
    del data[field]
    response = client.post("/login", data=data)
    assert response.status_code == status
    assert response.headers["content-type"].startswith("text/html")
    if field == "csrf_token":
        backend.allow_attempt.assert_not_awaited()
    backend.create_session.assert_not_awaited()


def test_login_form_limits(browser):
    client, backend = browser
    # Adding a fifth field to the four login fields must fail in either encoding.
    data = {**credentials(client), "next": JOBS, "extra": "unexpected"}
    assert client.post("/login", data=data).status_code == 400
    fields = {key: (None, value) for key, value in data.items()}
    assert client.post("/login", files=fields).status_code == 400
    assert (
        client.post("/login", files={"file": ("example.txt", b"x")}).status_code == 400
    )
    backend.allow_attempt.assert_not_awaited()
    backend.create_session.assert_not_awaited()


def test_denials(browser):
    client, backend = browser
    data = credentials(client)
    denied = client.post("/login", data={**data, "csrf_token": "wrong"})
    assert denied.status_code == 403 and "Could not verify the request." in denied.text
    assert (
        client.post(
            "/login", data=data, headers={"Origin": "https://outside.invalid"}
        ).status_code
        == 403
    )
    # Matching the incoming Host alone must never authorize an origin.
    assert (
        client.post(
            "/login", data=credentials(client), headers={"Origin": "https://testserver"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/login",
            data={**credentials(client), "csrf_token": "wrong"},
            headers={"Origin": "https://dashboard.example.com"},
        ).status_code
        == 403
    )
    backend.allow_attempt.assert_not_awaited()
    for field in ("password", "email"):
        response = client.post("/login", data={**credentials(client), field: "wrong"})
        assert (
            response.status_code == 401 and "Invalid email or password" in response.text
        )
    backend.allow_attempt.return_value = False
    limited = client.post("/login", data=credentials(client))
    assert limited.status_code == 429 and "Try again later." in limited.text
    backend.create_session.assert_not_awaited()
    assert "admin_session" not in client.cookies


def test_unavailable_store(browser):
    client, backend = browser
    backend.create_session.side_effect = OSError()
    assert client.post("/login", data=credentials(client)).status_code == 503
    assert "admin_session" not in client.cookies
    client.app.dependency_overrides[get_login_backend] = lambda: None
    unavailable = client.post("/login")
    assert (
        unavailable.status_code == 503
        and "Login is currently unavailable." in unavailable.text
    )
    assert client.get("/health").status_code == 200


def test_ingestion_guard(browser):
    client, _ = browser
    for headers in (
        [],
        [("Authorization", "wrong")],
        [("Authorization", "test-only")] * 2,
    ):
        assert (
            client.post("/ingestion/articles", headers=headers, json={}).status_code
            == 401
        )
    assert (
        client.post(
            "/ingestion/articles", headers={"Authorization": "test-only"}, json={}
        ).status_code
        == 422
    )


def test_session_actions(browser):
    client, backend = browser
    assert client.post("/login", data=credentials(client)).status_code == 303
    backend.session_exists.return_value = True
    headers = {"X-CSRF-Token": client.cookies["admin_csrf"]}
    path = "/ingestion/articles/jobs/42/cancel"
    with patch(
        "src.ingestion.routes.job_control.request_article_cancellation",
        return_value="cancelled",
    ) as cancel:
        assert client.post(path).status_code == 403
        assert client.post(path, headers={"X-CSRF-Token": "bad"}).status_code == 403
        assert (
            client.post(
                path, headers={**headers, "Origin": "https://other.invalid"}
            ).status_code
            == 403
        )
        cancel.assert_not_awaited()
        result = client.post(path, headers=headers)
        assert (
            result.status_code == 202 and result.headers["cache-control"] == "no-store"
        )
        cancel.assert_awaited_once()
        backend.session_exists.side_effect = OSError()
        assert client.post(path, headers=headers).status_code == 503
        assert (
            client.post(path, headers={"Authorization": "test-only"}).status_code == 202
        )
        backend.session_exists.side_effect = None
        backend.revoke_session.side_effect = OSError()
        assert client.post("/logout", headers=headers).status_code == 503
        assert "admin_session" in client.cookies


def test_dashboard_cookie_only(browser):
    client, backend = browser
    client.headers["Authorization"] = "test-only"
    anonymous = client.get(JOBS)
    assert anonymous.status_code == 303 and anonymous.headers["location"] == "/login"
    poll = client.get(JOBS, headers={"HX-Request": "true"})
    assert poll.status_code == 401 and poll.headers["HX-Redirect"] == "/login"
    assert client.post("/logout").status_code == 401
    client.cookies.set("admin_session", "test-session")
    backend.session_exists.return_value = True
    # Session checks run without a database. Storage checks exercise the real query.
    from datetime import UTC, datetime
    from src.ingestion.repositories.dashboard import JobPage

    empty = JobPage(1, 0, 0, datetime.now(UTC), None, [])
    with patch(
        "src.ingestion.routes.dashboard.read_job_page", return_value=empty
    ) as read:
        page = client.get(JOBS)
        read.assert_awaited_once()
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert 'lang="en"' in page.text and 'dir="ltr"' in page.text
    assert all(
        label in page.text
        for label in ("Main navigation", "Articles", "Log out", "Open menu")
    )
    assert "Ingestion jobs" in page.text and 'hx-post="/logout"' in page.text
    assert "test-session" not in page.text and "X-CSRF-Token" in page.text
    assert (
        'aria-controls="drawer"' in page.text and 'aria-controls="sidebar"' in page.text
    )
    assert '@keydown.meta.b.window="sidebarShortcut($event)"' in page.text
    assert (
        'aria-keyshortcuts="Meta+B"' in page.text
        and '@click="toggleSidebar()"' in page.text
    )
    # The initial width and labels must be settled before deferred Alpine runs.
    assert page.text.index(
        "localStorage.getItem('dashboard.sidebar.compact')"
    ) < page.text.index("</head>")
    assert "classList.contains('sidebar-compact')" in page.text
    assert "classList.toggle('sidebar-compact')" in page.text
    sidebar, drawer = page.text.split('id="sidebar"', 1)[1].split('id="drawer"', 1)
    assert "data-sidebar-label" in sidebar and "data-sidebar-label" not in drawer
    assert 'x-show="!compact"' not in sidebar and "compact ? 'w-23'" not in sidebar
    assert (
        "localStorage.setItem('dashboard.sidebar.compact', String(this.compact))"
        in page.text
    )
    for asset in ("htmx.min.js", "alpine.min.js"):
        assert f"/static/js/{asset}" in page.text
        assert client.get(f"/static/js/{asset}").status_code == 200
    backend.session_exists.return_value = False
    assert client.get(JOBS).status_code == 303
