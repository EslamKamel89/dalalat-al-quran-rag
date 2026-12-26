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
        self.assertFalse(settings.ip_rate_limit_enabled)
        self.assertFalse(settings.pr_debug)

    def test_retrieval_limits(self) -> None:
        with patch.dict(os.environ, clear=True):
            settings = Settings(_env_file=None)
            self.assertEqual(
                (
                    settings.retrieval_top_n_chunks,
                    settings.retrieval_per_article,
                    settings.retrieval_token_budget,
                    settings.retrieval_min_similarity,
                    settings.retrieval_candidate_limit,
                ),
                (8, 3, 6800, 0.35, 24),
            )
            for key, value in (
                ("top_n_chunks", 0),
                ("per_article", 9),
                ("candidate_limit", 7),
                ("candidate_limit", 101),
                ("token_budget", 100001),
                ("min_similarity", -1.1),
                ("min_similarity", 1.1),
                ("min_similarity", True),
                ("top_n_chunks", True),
            ):
                with self.subTest(key=key, value=value), self.assertRaises(
                    ValidationError
                ):
                    Settings(_env_file=None, **{f"retrieval_{key}": value})

    def test_environment_overrides_dotenv(self) -> None:
        with TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            dotenv.write_text(
                "APP_ENVIRONMENT=development\nAPP_SHOW_OPENAPI=true\n"
                "APP_PR_DEBUG=false\nUNRELATED_VALUE=ignored\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"APP_ENVIRONMENT": "production"}, clear=True):
                settings = Settings(_env_file=dotenv)

        self.assertEqual(settings.environment, "production")
        self.assertTrue(settings.show_openapi)
        self.assertFalse(settings.pr_debug)

    def test_invalid_environment_fails_validation(self) -> None:
        with patch.dict(os.environ, {"APP_ENVIRONMENT": "invalid"}, clear=True):
            with self.assertRaises(ValidationError) as error:
                Settings(_env_file=None)

        self.assertEqual(error.exception.errors()[0]["loc"], ("environment",))

    def test_ingestion_defaults_and_overrides(self) -> None:
        with patch.dict(os.environ, clear=True):
            defaults = Settings(_env_file=None)
        self.assertIsNone(defaults.openai_api_key)
        self.assertEqual(defaults.active_embedding_model, "openai-large-v1")
        self.assertEqual(defaults.indexing_batch_size, 10)
        self.assertEqual(defaults.embedding_batch_size, 32)
        self.assertEqual(defaults.embedding_concurrency, 2)
        self.assertEqual(defaults.embedding_timeout_seconds, 60)
        self.assertEqual(
            (defaults.chunk_size_tokens, defaults.chunk_overlap_tokens), (640, 64)
        )

        overrides = {
            "APP_INDEXING_BATCH_SIZE": "500",
            "APP_CHUNK_SIZE_TOKENS": "64",
            "APP_CHUNK_OVERLAP_TOKENS": "63",
            "APP_ACTIVE_EMBEDDING_MODEL": "fixture-v2",
            "APP_EMBEDDING_BATCH_SIZE": "1",
            "APP_EMBEDDING_CONCURRENCY": "8",
            "APP_EMBEDDING_TIMEOUT_SECONDS": "0.5",
            "APP_OPENAI_API_KEY": "fictional-test-secret",
        }
        with patch.dict(os.environ, overrides, clear=True):
            settings = Settings(_env_file=None)
        self.assertEqual(settings.indexing_batch_size, 500)
        self.assertEqual(
            (settings.chunk_size_tokens, settings.chunk_overlap_tokens), (64, 63)
        )
        self.assertEqual(settings.active_embedding_model, "fixture-v2")
        self.assertEqual(settings.embedding_batch_size, 1)
        self.assertEqual(settings.embedding_concurrency, 8)
        self.assertEqual(settings.embedding_timeout_seconds, 0.5)
        self.assertIsNotNone(settings.openai_api_key)
        self.assertNotIn(overrides["APP_OPENAI_API_KEY"], repr(settings))

    def test_invalid_ingestion_limits_hide_credentials(self) -> None:
        cases = {
            "APP_INDEXING_BATCH_SIZE": ["0", "501"],
            "APP_CHUNK_SIZE_TOKENS": ["63"],
            "APP_CHUNK_OVERLAP_TOKENS": ["-1", "640", "641"],
            "APP_ACTIVE_EMBEDDING_MODEL": [""],
            "APP_EMBEDDING_BATCH_SIZE": ["0", "33"],
            "APP_EMBEDDING_CONCURRENCY": ["0", "9"],
            "APP_EMBEDDING_TIMEOUT_SECONDS": ["0", "-1", "inf", "nan"],
        }
        for key, values in cases.items():
            for value in values:
                with self.subTest(setting=key, value=value):
                    env = {key: value, "APP_OPENAI_API_KEY": "fictional-test-secret"}
                    with patch.dict(os.environ, env, clear=True):
                        with self.assertRaises(ValidationError) as error:
                            Settings(_env_file=None)
                    self.assertNotIn(env["APP_OPENAI_API_KEY"], str(error.exception))

    def test_ingestion_timing(self) -> None:
        defaults = {
            "ingestion_recovery_grace_seconds": 60,
            "ingestion_recovery_cooldown_seconds": 60,
            "ingestion_dashboard_poll_seconds": 30,
        }
        with patch.dict(os.environ, clear=True):
            settings = Settings(_env_file=None)
            for name, value in defaults.items():
                self.assertEqual(getattr(settings, name), value)
                key = f"APP_{name.upper()}"
                with patch.dict(os.environ, {key: str(value + 1)}):
                    self.assertEqual(getattr(Settings(_env_file=None), name), value + 1)
                with patch.dict(os.environ, {key: "0"}), self.assertRaises(
                    ValidationError
                ):
                    Settings(_env_file=None)
