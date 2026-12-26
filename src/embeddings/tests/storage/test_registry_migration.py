import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest

from src.core.tests.persistence.postgres import postgres_settings  # noqa: F401


def test_populated_registry_migration(postgres_settings):
    """Exercise the prior head in a separate database on the disposable server."""
    settings = postgres_settings
    assert (
        re.fullmatch(r"storage_test_[0-9a-f]{32}", settings.postgres_db)
        and settings.postgres_host == "127.0.0.1"
    )
    database = "registry_" + uuid4().hex
    env = dict(
        os.environ,
        POSTGRES_DB=database,
        POSTGRES_HOST=settings.postgres_host,
        POSTGRES_PORT=str(settings.postgres_port),
        POSTGRES_USER=settings.postgres_user,
        POSTGRES_PASSWORD=settings.postgres_password.get_secret_value(),
    )

    def migrate(*args, blocked=None, module="alembic"):
        result = subprocess.run(
            [sys.executable, "-m", module, *args],
            cwd=Path(__file__).resolve().parents[4],
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        if blocked:
            assert result.returncode != 0 and blocked in result.stderr, result.stderr
        else:
            assert result.returncode == 0, result.stderr

    async def connect(name):
        return await asyncpg.connect(
            database=name,
            host=settings.postgres_host,
            port=settings.postgres_port,
            user=settings.postgres_user,
            password=env["POSTGRES_PASSWORD"],
        )

    async def verify():
        admin = await connect(settings.postgres_db)
        try:
            await admin.execute(f"CREATE DATABASE {database}")
        finally:
            await admin.close()
        migrate("upgrade", "071b7cb014c1")
        db = await connect(database)
        try:
            assert await db.fetchval("SELECT count(*) FROM embedding_models") == 0
            await db.execute(
                """
                INSERT INTO embedding_models(provider,model_name,dimensions,version,configuration)
                VALUES ('openai','text-embedding-3-large',3072,'1',
                    '{"input_format_version":"1","document_input":"plain_chunk_text",
                      "query_input":"plain_query_text"}');
                INSERT INTO ingestion_jobs(source_type,mode,phase,status,page_size,created_at)
                VALUES ('article','sync_only','synchronize','completed',10,now());
                INSERT INTO document_generations(source_type,source_id,status,expected_chunk_count,
                    persisted_chunk_count,created_at) VALUES ('article',17,'building',1,1,now());
                INSERT INTO document_chunks(generation_id,source_type,source_id,chunk_index,content)
                SELECT id,'article',17,0,'نص' FROM document_generations;
                INSERT INTO chunk_embeddings(chunk_id,embedding_model_id,embedding)
                SELECT c.id,m.id,array_fill(1::real,ARRAY[3072])::vector
                FROM document_chunks c CROSS JOIN embedding_models m;
            """
            )
            old = await db.fetchrow("SELECT id,configuration FROM embedding_models")
            migrate("upgrade", "head")
            assert await db.fetchval("SELECT count(*) FROM embedding_models") == 1
            migrate(module="src.core.seeders.system")
            rows = "SELECT * FROM embedding_models ORDER BY id"
            before = await db.fetch(rows)
            migrate(module="src.core.seeders.system")
            assert await db.fetch(rows) == before
            seed = await db.fetchrow(
                "SELECT * FROM embedding_models WHERE configuration_key='openai-large-v1'"
            )
            assert seed["id"] != old["id"]
            assert (
                seed["provider"],
                seed["model_name"],
                seed["dimensions"],
                seed["version"],
            ) == ("openai", "text-embedding-3-large", 3072, "1")
            assert json.loads(seed["configuration"]) == {
                "encoding": "cl100k_base",
                "max_input_tokens": 8192,
                "input_format_version": "v1",
            }
            assert await db.fetchval(
                "SELECT embedding_model_id IS NULL FROM ingestion_jobs"
            )
            assert await db.fetchval(
                "SELECT embedding_model_id IS NULL AND source_ingested_at IS NULL FROM document_generations"
            )
            with pytest.raises(
                asyncpg.UniqueViolationError,
                match="uq_embedding_models_configuration_key",
            ):
                await db.execute(
                    "UPDATE embedding_models SET configuration_key='openai-large-v1' WHERE id=$1",
                    old["id"],
                )

            async def blocked(reason="Downgrade would lose embedding registry history"):
                # A blocked downgrade must leave the database at its starting revision.
                before_revision = await db.fetchval(
                    "SELECT version_num FROM alembic_version"
                )
                assert before_revision is not None
                await asyncio.to_thread(
                    migrate, "downgrade", "071b7cb014c1", blocked=reason
                )
                assert (
                    await db.fetchval("SELECT version_num FROM alembic_version")
                    == before_revision
                )

            assert await db.fetchval("SELECT token_count IS NULL FROM document_chunks")
            await db.execute("UPDATE document_chunks SET token_count=14")
            await blocked("Downgrade would lose measured chunk token counts")
            assert await db.fetchval("SELECT token_count FROM document_chunks") == 14
            await db.execute("UPDATE document_chunks SET token_count=NULL")
            await db.execute(
                """
                INSERT INTO ingestion_job_items(job_id, source_type, upstream_id, source_id, title,
                    local_only, failed, failed_phase, incompatible_generation_id)
                SELECT id, 'article', 17, 17, 'fixture', true, true, 'embed', 73 FROM ingestion_jobs
            """
            )
            await blocked("Downgrade would lose incompatible generation history")
            await db.execute(
                "DELETE FROM ingestion_job_items WHERE incompatible_generation_id=73"
            )
            # Isolate each downgrade guard from the selector guard.
            await blocked()
            await db.execute("UPDATE embedding_models SET configuration_key=NULL")
            for table in ("ingestion_jobs", "document_generations"):
                with pytest.raises(asyncpg.ForeignKeyViolationError):
                    await db.execute(f"UPDATE {table} SET embedding_model_id=-1")
                await db.execute(
                    f"UPDATE {table} SET embedding_model_id=$1", seed["id"]
                )
                await blocked()
                assert (
                    await db.fetchval(f"SELECT embedding_model_id FROM {table}")
                    == seed["id"]
                )
                await db.execute(f"UPDATE {table} SET embedding_model_id=NULL")

            await db.execute("UPDATE document_generations SET source_ingested_at=now()")
            await blocked()
            await db.execute("UPDATE document_generations SET source_ingested_at=NULL")
            # The seeder must not silently claim an unkeyed configuration.
            migrate(
                module="src.core.seeders.system",
                blocked="Conflicting embedding configuration",
            )
            await db.execute("DELETE FROM embedding_models WHERE id=$1", seed["id"])
            migrate("downgrade", "071b7cb014c1")
            assert await db.fetchval("SELECT count(*) FROM embedding_models") == 1
            migrate("upgrade", "head")
            migrate("check")
            migrate(module="src.core.seeders.system")
            assert (
                await db.fetchrow(
                    "SELECT id,configuration FROM embedding_models WHERE configuration_key IS NULL"
                )
                == old
            )
            assert (
                await db.fetchval("SELECT embedding_model_id FROM chunk_embeddings")
                == old["id"]
            )
            assert (
                await db.fetchval(
                    "SELECT count(*) FROM embedding_models WHERE configuration_key='openai-large-v1'"
                )
                == 1
            )
            # With the legacy row missing, a keyed conflict rolls back its insertion.
            await db.execute("DELETE FROM chunk_embeddings")
            await db.execute(
                "DELETE FROM embedding_models WHERE configuration_key IS NULL"
            )
            await db.execute("UPDATE embedding_models SET version='changed'")
            migrate(
                module="src.core.seeders.system",
                blocked="Conflicting embedding configuration",
            )
            assert await db.fetchval("SELECT count(*) FROM embedding_models") == 1
            assert (
                await db.fetchval("SELECT version FROM embedding_models") == "changed"
            )
        finally:
            # The Compose fixture removes the entire isolated cluster at teardown.
            await db.close()

    asyncio.run(verify())
