import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.core.config.settings import Settings, get_settings


class RuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(__file__).resolve().parents[4]
        directory = self.enterContext(TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory)
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("APP_")
        }
        self.enterContext(patch.dict(os.environ, environment, clear=True))
        get_settings.cache_clear()
        self.addCleanup(get_settings.cache_clear)

    def test_import_is_silent_by_default(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", "from src.main import app"],
            env={**os.environ, "PYTHONPATH": str(self.root)},
            capture_output=True,
            text=True,
            timeout=20,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_enabled_startup_diagnostics_have_a_searchable_title(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", "from src.main import app"],
            env={**os.environ, "PYTHONPATH": str(self.root), "APP_PR_DEBUG": "true"},
            capture_output=True,
            text=True,
            timeout=20,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        titles = re.findall(r"DEBUG  (\w+\.\w+\.\w+)$", result.stderr, re.MULTILINE)
        self.assertEqual(len(titles), 2)
        self.assertEqual(titles[0], titles[1])
        self.assertIn("started", result.stderr)
        self.assertIn("success", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_startup_failure_reports_only_exception_type(self) -> None:
        from src.main import create_app

        error = RuntimeError("internal error detail")
        with (
            patch("src.main.FastAPI", side_effect=error),
            patch("src.main.pr") as diagnostic,
            self.assertRaises(RuntimeError) as raised,
        ):
            create_app()

        self.assertIs(raised.exception, error)
        diagnostic.assert_called_with(
            {"status": "failed", "error_type": "RuntimeError"},
            "App.create_app.startup",
        )

    def test_lifespan_and_health(self) -> None:
        from src.main import create_app

        settings = Settings(
            _env_file=None,
            environment="production",
            show_openapi=False,
            authorization_secret=SecretStr("test-only"),
        )
        with patch("src.main.get_settings", return_value=settings):
            with TestClient(create_app()) as client:
                response = client.get("/health")
                self.assertIs(client.app_state["settings"], settings)
                self.assertEqual(client.get("/openapi.json").status_code, 404)
                # Public routes follow normal method handling.
                self.assertEqual(client.post("/health").status_code, 405)
                headers = {"Authorization": "test-only"}
                self.assertEqual(
                    client.post("/health", headers=headers).status_code, 405
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_unconfigured_login(self) -> None:
        from src.main import create_app

        settings = Settings(_env_file=None, ADMIN_PASSWORD_HASH=None, ADMIN_EMAIL="")
        with patch("src.main.get_settings", return_value=settings):
            with TestClient(create_app()) as client:
                response = client.get("/login", follow_redirects=False)

        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.headers["content-type"].startswith("text/html"))
        self.assertIn("Log in", response.text)
        self.assertIn("Login is currently unavailable.", response.text)
        self.assertIn('lang="en"', response.text)
        self.assertIn('dir="ltr"', response.text)
        self.assertNotIn("cdn.jsdelivr.net", response.text)
        self.assertNotIn("<form", response.text)
        self.assertNotIn("set-cookie", response.headers)

    def test_openapi_can_be_enabled(self) -> None:
        from src.main import create_app

        settings = Settings(
            _env_file=None, environment="development", show_openapi=True
        )
        with patch("src.main.get_settings", return_value=settings):
            with TestClient(create_app()) as client:
                response = client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        schema = response.json()
        self.assertIn("get", schema["paths"]["/health"])
        evidence = schema["components"]["schemas"]["ArticleEvidence"]
        self.assertIn("chunk_url", evidence["required"])
        self.assertNotIn("article_url", evidence["properties"])
