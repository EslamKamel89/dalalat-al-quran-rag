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

Pytest starts the API, PostgreSQL, and Redis using `compose.yaml` and
`compose.test.yaml` under a unique Compose project name. The test stack has
no published ports and uses disposable credentials and volumes. The suite
removes the stack and its volumes when the integration check finishes.
