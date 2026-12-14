## Start in development

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

## Run the full test suite

From the repository root with Python 3.13 and Docker Compose available,
install the dependencies into the local virtual environment once:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-test.txt
```

With Docker running, execute:

```bash
.venv/bin/python -m pytest
```

Pytest uses disposable credentials and volumes in uniquely named Compose
projects. The runtime check starts the API, PostgreSQL, and Redis without
publishing ports. The storage checks start a separate PostgreSQL instance
with a Docker-assigned port bound to loopback so the local Alembic and
SQLModel sessions can connect. The suite removes each project and its volumes.

## Create the empty migration

```bash
.venv/bin/python -m alembic revision -m "message"
```

## db_migrate

```bash
db_migrate() {
    docker compose  -f compose.yaml -f compose.dev.yaml \
        run --rm --no-deps \
        -v "$PWD/migrations:/app/migrations" \
        api python -m alembic "$@"
}
```

## auto generate the migrations

```bash
docker compose  -f compose.yaml -f compose.dev.yaml up --build -d --wait

db_migrate upgrade head
db_migrate revision --autogenerate -m "create article and embedding tables"
```

## to upgrade head

```bash
db_migrate upgrade head
```

## check recorded revision and schema drift

```bash
db_migrate current
db_migrate check
```
