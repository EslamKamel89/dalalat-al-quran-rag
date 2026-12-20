# Development commands

Run from the repository root in Bash with Docker running. Define the [shell helpers](#shell-helpers) once in each new terminal, then choose a scenario.

| I want to… | Start here |
| --- | --- |
| Start from a new checkout or empty database | [First setup](#first-setup) |
| Start, inspect or stop the app | [Daily development](#daily-development) |
| Apply migrations and seed defaults without losing data | [Upgrade an existing database](#upgrade-an-existing-database) |
| Fix a failed database connection or check the schema | [Database checks](#database-checks) |
| Delete development data and start over | [Reset development data](#reset-development-data) |
| Run experiments with separate volumes | [Disposable playground](#disposable-playground) |
| Install dependencies or run pytest | [Local setup and tests](#local-setup-and-tests) |
| Create an Alembic revision | [New migrations](#new-migrations) |

## Shell helpers

Paste this block once. It defines commands without starting containers. The migration helper mounts the working tree so generated revisions appear under `migrations/`.

```bash
dev() {
    docker compose -f compose.yaml -f compose.dev.yaml "$@"
}

db_migrate() {
    dev run --rm --no-deps \
        -v "$PWD/migrations:/app/migrations" \
        api python -m alembic "$@"
}

db_seed() {
    dev run --rm --no-deps api python -m src.core.seeders.system
}

dev_init() {
    dev build api &&
    dev up -d --wait postgres &&
    db_migrate upgrade head &&
    db_seed &&
    db_migrate current &&
    db_migrate check &&
    dev up -d --wait &&
    dev ps
}

playground() {
    docker compose -p dalalat-playground \
        -f compose.yaml \
        -f compose.dev.yaml \
        -f compose.test.yaml \
        "$@"
}
```

## First setup

**1. Configure the environment.** Create `.env` only if absent. Set `POSTGRES_PASSWORD` in it before continuing.

```bash
if [ ! -f .env ]; then cp .env.example .env; fi
```

**2. Initialize and start the app.** With the helpers loaded, run the entire sequence with one command.

```bash
dev_init
```

This builds the API, waits for PostgreSQL, applies migrations, seeds system data, checks the revision and schema, then starts the full stack. Each step runs only if the previous one succeeded. The [system seeder](src/core/seeders/system.py) installs model defaults. It does not ingest articles.

**3. Verify startup.** Expect healthy API, PostgreSQL and Redis containers. Open [the health endpoint](http://127.0.0.1:8000/health) or use the port shown by `dev ps` if you changed `API_PORT`.

## Daily development

### Start an initialized app

```bash
dev up -d --wait
dev ps
```

### Follow logs

Press Ctrl+C to stop following logs. The containers keep running.

```bash
dev logs --tail=100 -f api
```

### Run the playground against development data

[The playground](src/playground.py) runs inside the API container and can modify development data. Use the [disposable playground](#disposable-playground) for isolated experiments.

```bash
dev exec api python -m src.playground
```

### Stop the app and keep data

```bash
dev down
```

## Upgrade an existing database

For an older database, first review the [PostgreSQL upgrade guide](docs/local_postgres_reset.md). Back up any data you need and pause ingestion. After pulling schema or dependency changes, stop the stack while keeping its volumes, then run the initialization sequence.

```bash
dev down && dev_init
```

Alembic applies outstanding revisions. The seeder preserves matching rows and inserts missing defaults. If a configuration conflicts, inspect the registry before retrying.

## Database checks

### Fix a hostname error during migration

If you see `socket.gaierror: [Errno -2] Name or service not known`, check PostgreSQL first. Both helpers use `--no-deps`, so they cannot start PostgreSQL themselves. Creating a volume alone does not start the service.

```bash
dev up -d --wait postgres &&
db_migrate upgrade head &&
db_seed
```

If it still fails, check `dev ps -a` and `dev logs --tail=100 postgres`. Run `dev_init` to finish setup once the problem is resolved.

### Check the current revision and schema drift

```bash
dev up -d --wait postgres &&
db_migrate current &&
db_migrate check
```

### Inspect seeded models

```bash
dev exec -T postgres sh -c 'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT id, configuration_key, provider, model_name, dimensions
FROM embedding_models ORDER BY id;
SQL
```

A fresh seeded database has a legacy row with a null key and a selectable `openai-large-v1` row.

## Reset development data

**Destructive. Choose one option only.** Back up anything you need first. Verify that Docker targets your local development project. Stop if the context, project or volume names are unexpected.

```bash
docker context show
dev config --volumes
dev ps -a
docker volume ls --filter label=com.docker.compose.project=dalalat-al-quran-rag
```

The examples assume the default Compose project `dalalat-al-quran-rag`. If you override the project name, verify the actual volume names before proceeding.

### Option A — Reset PostgreSQL only

**Deletes all development PostgreSQL data.** Redis survives, including queued work that could reference deleted records. Use this option only when those queues are safe to keep.

```bash
dev down &&
docker volume rm dalalat-al-quran-rag_postgres_data &&
dev_init
```

### Option B — Reset PostgreSQL and Redis

**Deletes both development volumes, including articles, vectors, job history and queued work.** This is the clean start for the entire development stack.

```bash
dev down --volumes &&
dev_init
```

Both options rebuild the schema, seed system data and start the app. Check the health endpoint and [inspect the seeded models](#inspect-seeded-models) afterward.

## Disposable playground

The `dalalat-playground` Compose project has separate containers, a network and named volumes. Use the [shell helpers](#shell-helpers) from the top of this page.

### 1. Initialize the isolated database

Rebuild the API image after migration or dependency changes.

```bash
playground build api &&
playground up -d --wait postgres &&
playground run --rm --no-deps api python -m alembic upgrade head &&
playground run --rm --no-deps api python -m src.core.seeders.system
```

### 2. Run an experiment

Repeat this command as needed. The database retains data between runs.

```bash
playground run --rm --no-deps api python -m src.playground
```

### 3. Clean up

**This deletes all disposable playground data.** The development volumes remain intact.

```bash
playground down -v
```

## Local setup and tests

### Create the virtual environment

Use Python 3.13. Install dependencies on first setup and whenever requirements change.

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-test.txt
```

### Run the full suite

```bash
.venv/bin/python -m pytest
```

Pytest creates uniquely named Compose projects with disposable credentials and volumes. Runtime checks start the API, PostgreSQL and Redis without publishing ports. Storage checks bind PostgreSQL to a Docker-assigned loopback port for local Alembic and SQLModel sessions. The suite removes its projects and volumes afterward.

## New migrations

Choose one method. Replace the example message with a description of your schema change. Keep system defaults in the [system seeder](src/core/seeders/system.py).

### Blank revision

Use the [local virtual environment](#local-setup-and-tests).

```bash
.venv/bin/python -m alembic revision -m "describe the schema change"
```

### Autogenerated revision

Define the [shell helpers](#shell-helpers) first. Bring the database to the current revision before comparing it with your models.

```bash
dev build api &&
dev up -d --wait postgres &&
db_migrate upgrade head &&
db_migrate revision --autogenerate -m "describe the schema change"
```

Review both upgrade and downgrade operations before applying the new revision.
