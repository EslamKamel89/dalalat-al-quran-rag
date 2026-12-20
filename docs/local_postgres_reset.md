# Step 7 local PostgreSQL upgrade

## Existing development database

The last documented development rebuild used the revised `eea54a68db7d` and `826905648d0f` migrations. Check the actual database before upgrading. A revision ID alone cannot distinguish the original scripts from their revised versions.

Run from the repository root with the local development environment selected. Back up local data and pause ingestion first. These commands use the development Compose files and rebuild the API image so it contains the current migrations.

```bash
docker context show
docker compose -f compose.yaml -f compose.dev.yaml build api
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait postgres
docker compose -f compose.yaml -f compose.dev.yaml run --rm --no-deps api python -m alembic current
docker compose -f compose.yaml -f compose.dev.yaml exec -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT enum_range(NULL::article_indexing_status);
SELECT enum_range(NULL::ingestion_mode), enum_range(NULL::ingestion_phase);
SELECT column_name, is_nullable FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'ingestion_jobs'
  AND column_name IN ('mode', 'phase');
SQL
```

For the revised baseline expect `pending, cleaned, chunked, indexed, skipped`, all five modes and four phases, and required mode and phase columns. Stop on an older schema, unexpected revision or missing columns. Preserve the volume and review a forward migration before proceeding.

From that verified baseline or a later revision on this chain, apply the outstanding revisions in order. Alembic handles already applied revisions.

```bash
docker compose -f compose.yaml -f compose.dev.yaml run --rm --no-deps api python -m alembic upgrade head
docker compose -f compose.yaml -f compose.dev.yaml run --rm --no-deps api python -m src.core.seeders.system
docker compose -f compose.yaml -f compose.dev.yaml run --rm --no-deps api python -m alembic current
docker compose -f compose.yaml -f compose.dev.yaml run --rm --no-deps api python -m alembic check
```

Expect head `5185606d4d6d` and no pending schema operations. The forward chain adds local work and failure phases (`071b7cb014c1`), the registry and source snapshot (`c38ba48d8ef3`), incompatible generation history (`ccb67868dc86`) and token counts (`5185606d4d6d`). Keep the historical plain-text seed and the separate `openai-large-v1` row. Run the system seeder even if already at head. No volume reset is needed. Downgrade across the registry revision refuses to drop populated configuration keys.

## Historical disposable rebuild at checkpoint 9B

The following procedure documents a one-time exception. Skip it for normal upgrades.

This permanently deletes all databases in the local project PostgreSQL volume. Use only on the development machine with disposable data. The Redis volume stays intact. The edited revisions keep their IDs, so upgrading an existing database at head skips the changes.

Run from the repository root with Docker Desktop running and the development .env in place. Confirm the Docker context points to your local machine.

```bash
docker context show
docker volume inspect dalalat-al-quran-rag_postgres_data --format '{{.Name}} {{json .Labels}}'
```

Confirm the Compose project is dalalat-al-quran-rag and the volume label is postgres_data. If the volume does not exist, skip removal and start with the fresh migration block.

### Remove only PostgreSQL data

```bash
docker compose -f compose.yaml -f compose.dev.yaml down &&
docker volume rm dalalat-al-quran-rag_postgres_data
```

Expect the exact deleted volume name. Stop on any error.

### Run all revisions from an empty database

```bash
(
  set -e
  local_stack() { docker compose -f compose.yaml -f compose.dev.yaml "$@"; }
  local_stack build api
  local_stack up -d --wait postgres
  local_stack run --rm --no-deps api python -m alembic upgrade head
  local_stack run --rm --no-deps api python -m src.core.seeders.system
  local_stack run --rm --no-deps api python -m alembic current
  local_stack run --rm --no-deps api python -m alembic check
  local_stack exec -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT enum_range(NULL::article_indexing_status);
SELECT enum_range(NULL::ingestion_mode), enum_range(NULL::ingestion_phase);
SELECT column_name, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'ingestion_jobs'
  AND column_name IN ('mode', 'phase');
SELECT configuration->>'document_input' FROM embedding_models;
SELECT extname FROM pg_extension WHERE extname = 'vector';
SQL
)
```

At 9B the head was 826905648d0f. A fresh build today reaches 5185606d4d6d. Expect no new upgrade operations and these results.

- Article milestones are pending, cleaned, chunked, indexed and skipped in that order.
- Modes are sync_only, prepare_only, chunk_only, embed_only and full. Phases are synchronize, prepare, chunk and embed.
- Both job columns are required. Only mode has a default of full.
- The original seed returns plain_chunk_text, the prefixed seed returns null for document_input, and the vector extension exists.

After verification, restart the development services.

```bash
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait
```
