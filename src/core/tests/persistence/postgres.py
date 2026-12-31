import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.fixture(scope="session")
def postgres_template(tmp_path_factory):
    """Migrate, verify and seed one disposable database for the pytest session."""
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
        "docker",
        "compose",
        "--env-file",
        os.devnull,
        "-p",
        f"dalalat-storage-{uuid4().hex}",
        "-f",
        "compose.yaml",
        "-f",
        str(override),
    ]

    def run(*command):
        result = subprocess.run(
            command,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def scalar(sql):
        return run(
            *compose,
            "exec",
            "-T",
            "postgres",
            "psql",
            "-U",
            env["POSTGRES_USER"],
            "-d",
            env["POSTGRES_DB"],
            "-Atc",
            sql,
        )

    run("docker", "info", "--format", "{{.ServerVersion}}")
    try:
        run(*compose, "up", "-d", "--wait", "--wait-timeout", "120", "postgres")
        address = run(*compose, "port", "postgres", "5432")
        env["POSTGRES_PORT"] = address.rsplit(":", 1)[1]
        migration = (sys.executable, "-m", "alembic")
        assert scalar("SELECT extname FROM pg_extension WHERE extname = 'vector'") == ""
        run(*migration, "upgrade", "dc7401cb63e0")
        assert (
            scalar("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            == "vector"
        )
        assert scalar("SELECT to_regclass('public.articles') IS NULL") == "t"
        # Upgrade a legacy article search in place. Its original rank and score survive.
        run(*migration, "upgrade", "499fe46250f3")
        scalar(
            """INSERT INTO retrieval_history(created_at,channel,outcome,question,matches)
                  VALUES (now(),'mcp','success','fixture','[{"chunk_id":91,"score":0.8}]')"""
        )
        run(*migration, "upgrade", "head")
        assert (
            scalar(
                """SELECT count(*) FROM retrieval_history
                         WHERE resource_outcomes IS NULL AND question='fixture'
                         AND matches='[{"chunk_id":91,"score":0.8}]'::jsonb"""
            )
            == "1"
        )
        assert (
            scalar("SELECT to_regclass('ingestion_job_items')") == "ingestion_job_items"
        )
        run(*migration, "downgrade", "eea54a68db7d")
        for table in ("ingestion_jobs", "ingestion_job_items", "retrieval_history"):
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

        settings = Settings(
            _env_file=None,
            POSTGRES_HOST=env["POSTGRES_HOST"],
            POSTGRES_PORT=env["POSTGRES_PORT"],
            POSTGRES_DB=env["POSTGRES_DB"],
            POSTGRES_USER=env["POSTGRES_USER"],
            POSTGRES_PASSWORD=env["POSTGRES_PASSWORD"],
        )
        yield settings, scalar
    finally:
        run(*compose, "down", "--volumes", "--remove-orphans")


@pytest.fixture(scope="module")
def postgres_settings(postgres_template):
    """Give each module an independent copy of the verified schema and seeds."""
    settings, scalar = postgres_template
    # A committed job 42 in one module must never appear in the next module.
    database = "storage_test_" + uuid4().hex
    scalar(f"CREATE DATABASE {database} TEMPLATE storage_test")
    try:
        yield settings.model_copy(update={"postgres_db": database})
    finally:
        scalar(f"DROP DATABASE {database}")
