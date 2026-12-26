import warnings
from getpass import GetPassWarning
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from argon2 import PasswordHasher
from argon2.low_level import Type
from fastapi.testclient import TestClient

from src.auth.commands import hash_password
from src.auth.dependencies.sessions import get_login_backend
from src.auth.services.sessions import csrf_token
from src.core.config.settings import Settings
from src.main import create_app


def test_hash_assignment(capsys):
    password = " fictional passphrase "
    with patch.object(hash_password, "getpass", side_effect=[password, password]):
        hash_password.main()
    output = capsys.readouterr()
    assert output.err == "" and password not in output.out
    assert output.out.startswith("ADMIN_PASSWORD_HASH='$argon2id$")
    assert output.out.endswith("'\n")
    assert PasswordHasher().verify(output.out.split("'")[1], password)


@pytest.mark.parametrize(
    "answers, message",
    [
        ([""], "cannot be empty"),
        (["private", "different"], "do not match"),
        ([EOFError()], "Cancelled"),
        (["private", KeyboardInterrupt()], "Cancelled"),
    ],
)
def test_aborted_password(answers, message, capsys):
    with patch.object(hash_password, "getpass", side_effect=answers):
        with pytest.raises(SystemExit, match=message):
            hash_password.main()
    assert capsys.readouterr().out == ""


def test_no_visible_input_fallback(capsys):
    def fallback(prompt):
        warnings.warn("visible input", GetPassWarning)
        pytest.fail("Visible password input allowed")

    with patch.object(hash_password, "getpass", fallback):
        with pytest.raises(SystemExit, match="interactive terminal"):
            hash_password.main()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "field, value",
    [
        ("ADMIN_EMAIL", " "),
        ("ADMIN_PASSWORD_HASH", "malformed"),
        ("ADMIN_PASSWORD_HASH", None),
        ("SESSION_TTL_SECONDS", 0),
        ("login_window_seconds", 0),
        ("login_max_attempts", -1),
    ],
)
def test_disabled_login(field, value):
    options = dict(
        ADMIN_EMAIL="admin@example.org",
        ADMIN_PASSWORD_HASH=PasswordHasher(memory_cost=1024).hash("example"),
    )
    options[field] = value
    settings = Settings(_env_file=None, **options)
    request = SimpleNamespace(state=SimpleNamespace(login_backend=object()))
    assert get_login_backend(request, settings) is None


def test_wrong_argon_variant():
    settings = Settings(
        _env_file=None,
        ADMIN_EMAIL="admin@example.org",
        ADMIN_PASSWORD_HASH=PasswordHasher(type=Type.I, memory_cost=1024).hash("test"),
    )
    request = SimpleNamespace(state=SimpleNamespace(login_backend=object()))
    assert get_login_backend(request, settings) is None


def test_session_bound_management():
    settings = Settings(_env_file=None, authorization_secret="test-only")
    backend = AsyncMock()
    backend.session_exists.return_value = True
    with (
        patch("src.main.get_settings", return_value=settings),
        TestClient(create_app()) as client,
        patch(
            "src.ingestion.routes.job_control.request_article_cancellation"
        ) as cancel,
    ):
        client.app.dependency_overrides[get_login_backend] = lambda: backend
        path = "/ingestion/articles/jobs/42/cancel"
        client.cookies.set("admin_session", "second")
        token = ("X-CSRF-Token", csrf_token("second"))
        # A token copied from the first session cannot cancel job 42.
        for headers in [
            [("X-CSRF-Token", csrf_token("first"))],
            [token, token],
            [token, ("Origin", "https://other.example.org")],
            [("Authorization", "test-only"), ("Authorization", "test-only")],
        ]:
            assert client.post(path, headers=headers).status_code == 403
        cancel.assert_not_awaited()
        cancel.return_value = None
        response = client.post(path, headers=[token, ("Authorization", "invalid")])
        assert response.status_code == 409
        cancel.assert_awaited_once()
