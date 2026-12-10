import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from src.core.config.settings import Settings


class SettingsTests(unittest.TestCase):
    def test_defaults(self) -> None:
        with patch.dict(os.environ, clear=True):
            settings = Settings(_env_file=None)

        self.assertEqual(settings.environment, "development")
        self.assertFalse(settings.show_openapi)
        self.assertFalse(settings.pr_debug)

    def test_environment_overrides_dotenv(self) -> None:
        with TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            dotenv.write_text(
                "APP_ENVIRONMENT=development\nAPP_SHOW_OPENAPI=true\n"
                "APP_PR_DEBUG=false\nUNRELATED_VALUE=ignored\n",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ, {"APP_ENVIRONMENT": "production"}, clear=True
            ):
                settings = Settings(_env_file=dotenv)

        self.assertEqual(settings.environment, "production")
        self.assertTrue(settings.show_openapi)
        self.assertFalse(settings.pr_debug)

    def test_invalid_environment_fails_validation(self) -> None:
        with patch.dict(os.environ, {"APP_ENVIRONMENT": "invalid"}, clear=True):
            with self.assertRaises(ValidationError) as error:
                Settings(_env_file=None)

        self.assertEqual(error.exception.errors()[0]["loc"], ("environment",))
