import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest


# Each importing test module owns a separate Compose project. Release its
# network before the next module allocates another disposable PostgreSQL.
@pytest.fixture(scope="module")
def postgres_settings(tmp_path_factory):
    root = Path(__file__).resolve().parents[4]
    override = tmp_path_factory.mktemp("postgres") / "compose.yaml"
    override.write_text(
        'services:\n  postgres:\n    ports: ["127.0.0.1::5432"]\n',
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_DB": "storage_test",
        "POSTGRES_USER": "storage_test",
        "POSTGRES_PASSWORD": "disposable-storage-test",
        "APP_PR_DEBUG": "false",
    }
    compose = [
        "docker", "compose", "--env-file", os.devnull, "-p",
        f"dalalat-storage-{uuid4().hex}", "-f", "compose.yaml", "-f", str(override),
    ]

    def run(*command):
        result = subprocess.run(
            command, cwd=root, env=env, capture_output=True, text=True, timeout=180,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def scalar(sql):
        return run(
            *compose, "exec", "-T", "postgres", "psql", "-U", env["POSTGRES_USER"],
            "-d", env["POSTGRES_DB"], "-Atc", sql,
        )

    run("docker", "info", "--format", "{{.ServerVersion}}")
    try:
        run(*compose, "up", "-d", "--wait", "--wait-timeout", "120", "postgres")
        address = run(*compose, "port", "postgres", "5432")
        env["POSTGRES_PORT"] = address.rsplit(":", 1)[1]
        migration = (sys.executable, "-m", "alembic")
        assert scalar("SELECT extname FROM pg_extension WHERE extname = 'vector'") == ""
        run(*migration, "upgrade", "dc7401cb63e0")
        assert scalar("SELECT extname FROM pg_extension WHERE extname = 'vector'") == "vector"
        assert scalar("SELECT to_regclass('public.articles') IS NULL") == "t"
        run(*migration, "upgrade", "head")
        assert scalar("SELECT to_regclass('ingestion_job_items')") == "ingestion_job_items"
        run(*migration, "downgrade", "eea54a68db7d")
        for table in ("ingestion_jobs", "ingestion_job_items"):
            assert scalar(f"SELECT to_regclass('{table}') IS NULL") == "t"
        for enum in ("mirror_action", "ingestion_job_status"):
            assert scalar(f"SELECT to_regtype('{enum}') IS NULL") == "t"
        assert scalar("SELECT to_regtype('source_type')") == "source_type"
        run(*migration, "upgrade", "head")
        run(*migration, "check")
        assert scalar("SELECT count(*) FROM embedding_models") == "0"
        run(sys.executable, "-m", "src.core.seeders.system")
        assert scalar("SELECT count(*) FROM embedding_models") == "2"
        from src.core.config.settings import Settings

        yield Settings(
            _env_file=None,
            POSTGRES_HOST=env["POSTGRES_HOST"],
            POSTGRES_PORT=env["POSTGRES_PORT"],
            POSTGRES_DB=env["POSTGRES_DB"],
            POSTGRES_USER=env["POSTGRES_USER"],
            POSTGRES_PASSWORD=env["POSTGRES_PASSWORD"],
        )
    finally:
        run(*compose, "down", "--volumes", "--remove-orphans")
