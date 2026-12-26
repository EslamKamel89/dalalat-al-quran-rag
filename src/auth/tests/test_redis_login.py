import os
import subprocess
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from redis import Redis
from redis.asyncio import Redis as AsyncRedis

from src.auth.services.sessions import LoginBackend
from src.auth.tests.test_login import credentials
from src.core.config.settings import Settings
from src.main import create_app


def test_redis_login(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_IP_RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("APP_LOGIN_WINDOW_SECONDS", "23")
    monkeypatch.setenv("APP_LOGIN_MAX_ATTEMPTS", "4")
    monkeypatch.setenv("APP_PUBLIC_ORIGIN", "https://dashboard.example.com")
    override = tmp_path / "redis.yaml"
    override.write_text('services:\n  redis:\n    ports: ["127.0.0.1::6379"]\n')
    project = f"login-test-{uuid4().hex}"

    def compose(*args):
        return subprocess.run(
            [
                "docker",
                "compose",
                "--env-file",
                os.devnull,
                "-p",
                project,
                "-f",
                "compose.yaml",
                "-f",
                str(override),
                *args,
            ],
            cwd=Path(__file__).resolve().parents[3],
            env={**os.environ, "POSTGRES_PASSWORD": "disposable"},
            check=True,
            capture_output=True,
            text=True,
            timeout=90,
        ).stdout.strip()

    try:
        compose("up", "-d", "--wait", "redis")
        port = int(compose("port", "redis", "6379").rsplit(":", 1)[1])
        settings = Settings(
            _env_file=None,
            ADMIN_EMAIL="admin@example.com",
            ADMIN_PASSWORD_HASH=PasswordHasher(memory_cost=1024).hash("example"),
            SESSION_TTL_SECONDS=2,
            authorization_secret="test-only",
        )
        with (
            Redis(host="127.0.0.1", port=port) as store,
            patch("src.main.get_settings", return_value=settings),
            patch(
                "src.auth.services.sessions.Redis",
                side_effect=lambda **options: AsyncRedis(
                    **{**options, "host": "127.0.0.1", "port": port}
                ),
            ),
            TestClient(create_app(), follow_redirects=False) as client,
        ):
            client.headers["Origin"] = "https://dashboard.example.com"
            backend = client.app_state["login_backend"]
            assert client.post("/login", data=credentials(client)).status_code == 303
            first = client.cookies["admin_session"]
            key = backend.session_key(first)
            assert 0 < store.ttl(key) <= 2 and first not in key
            rotated = settings.model_copy(update={"admin_email": "other@example.com"})
            # A credential change invalidates the old cookie while its key still exists.
            first_headers = {"X-CSRF-Token": client.cookies["admin_csrf"]}
            client.app_state["login_backend"] = LoginBackend(backend.store, rotated)
            assert client.post("/logout", headers=first_headers).status_code == 401
            assert store.exists(key)
            client.app_state["login_backend"] = backend
            assert client.post("/login", data=credentials(client)).status_code == 303
            assert client.cookies["admin_session"] != first
            second = client.cookies["admin_session"]
            headers = {"X-CSRF-Token": client.cookies["admin_csrf"]}
            assert client.post("/logout").status_code == 403
            assert store.exists(backend.session_key(second))
            assert client.post("/logout", headers=headers).status_code == 204
            assert (
                "admin_session" not in client.cookies
                and "admin_csrf" not in client.cookies
            )
            assert not store.exists(backend.session_key(second))
            assert store.exists(key)
            # A saved cookie cannot reopen the revoked session.
            replay = {**headers, "Cookie": f"admin_session={second}"}
            assert client.post("/logout", headers=replay).status_code == 401
            data = {**credentials(client), "password": "wrong"}
            for _ in range(2):
                assert client.post("/login", data=data).status_code == 401
                data = {**credentials(client), "password": "wrong"}
            assert client.post("/login", data=data).status_code == 429
            (counter,) = store.scan_iter("dalalat:auth:attempts:*")
            assert 0 < store.ttl(counter) <= 23
            # With IP limits off, the same address can log in despite the existing block.
            unlimited = settings.model_copy(update={"ip_rate_limit_enabled": False})
            client.app_state["login_backend"] = LoginBackend(backend.store, unlimited)
            attempts = store.get(counter)
            assert client.post("/login", data=credentials(client)).status_code == 303
            assert store.get(counter) == attempts
            client.app_state["login_backend"] = backend
            store.pexpire(counter, 100)
            deadline = monotonic() + 5
            while store.exists(key, counter) and monotonic() < deadline:
                sleep(0.05)
            assert not store.exists(key, counter)
            expired = {**first_headers, "Cookie": f"admin_session={first}"}
            assert client.post("/logout", headers=expired).status_code == 401
            assert client.post("/login", data=credentials(client)).status_code == 303
            data = credentials(client)
            compose("stop", "-t", "1", "redis")
            client.cookies.delete("admin_session")
            assert client.get("/login").status_code == 503
            assert client.post("/login", data=data).status_code == 503
            assert "admin_session" not in client.cookies
            assert client.get("/health").status_code == 200
            assert (
                client.post(
                    "/ingestion/articles",
                    json={},
                    headers={"Authorization": "test-only"},
                ).status_code
                == 422
            )
    finally:
        compose("down", "--volumes")
