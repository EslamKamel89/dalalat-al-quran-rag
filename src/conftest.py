"""Register the shared PostgreSQL fixture once for all feature tests."""

from src.core.tests.persistence.postgres import postgres_template  # noqa: F401
