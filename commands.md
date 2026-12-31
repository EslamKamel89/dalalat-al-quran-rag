# Development commands

Run from the repository root in Bash with Docker running. Define the [shell helpers](#shell-helpers) once in each new terminal, then choose a scenario.

| I want to… | Start here |
| --- | --- |
| Start from a new checkout or empty database | [First setup](#first-setup) |
| Start, inspect or stop the app | [Daily development](#daily-development) |
| Insert one article for UI review | [One-time article demo](#one-time-article-demo) |
| Apply migrations and seed defaults without losing data | [Upgrade an existing database](#upgrade-an-existing-database) |
| Fix a failed database connection or check the schema | [Database checks](#database-checks) |
| Delete development data and start over | [Reset development data](#reset-development-data) |
| Run experiments with separate volumes | [Disposable playground](#disposable-playground) |
| Format all Python code | [Black](#format-the-full-python-codebase) |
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
    dev build api worker &&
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

Build the [frontend assets](#frontend-assets) before starting Compose if the generated files are missing or outdated.

**1. Configure the environment.** Create `.env` only if absent. Set `POSTGRES_PASSWORD` in it before continuing. For the full development stack, configure [development dashboard access](#development-dashboard-access) first.

```bash
if [ ! -f .env ]; then cp .env.example .env; fi
```

**2. Initialize and start the app.** With the helpers loaded, run the entire sequence with one command.

```bash
dev_init
```

This builds the API and worker, waits for PostgreSQL, applies migrations, seeds system data, checks the revision and schema, then starts the full stack. Each step runs only if the previous one succeeded. The [system seeder](src/core/seeders/system.py) installs model defaults. It does not ingest articles.

**3. Verify startup.** Expect healthy API, PostgreSQL and Redis containers and a running worker. The worker can consume previously queued jobs immediately. Check `/health` on the development hostname. To verify the API inside Compose independently of the tunnel, run

```bash
dev exec -T api python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/health', timeout=5).status)"
```

Expect HTTP 200.

## One-time article demo

Use only on the local development database you intend to reset after UI review. The synthetic vectors are searchable but have no semantic meaning. Both jobs represent one example article. The earlier build fails during embedding and lacks its last vector. The later build is complete and active.

Define the shell helpers above. Use a migrated, running PostgreSQL instance with system models seeded and no queued or running article jobs. The development API image needs network access to IOQS. Run once from the repository root.

```bash
dev run --rm --no-deps api python -m src.articles.seeders.demo
```

The command checks at most three upstream pages, preferring 3–5 natural chunks and otherwise choosing the closest available count to four. It prints the article IDs, active generation ID and chunk count per build. It creates no model, calls no embedding provider and publishes no job. A duplicate upstream ID or a failed write leaves existing records intact.

With the development API and Redis running, open `/login` on the development hostname and choose **Articles** or open `/diagnostics/articles` directly. Search for the printed local ID, check both IDs in the result and choose **View**. Review the original and cleaned text, passage boundaries, generation, chunks, vectors and job history.

Select **Generations**, choose **View chunks** and compare the failed and active builds. Expand one vector or inspect the reconstructed input. Use **Command+B** on macOS to toggle navigation outside editable fields. The desktop sidebar remembers its state independently of the mobile drawer. See the [dashboard reference](docs/spec.md#read-only-article-dashboard).

After UI review, manually reinitialize the local database before real ingestion. Do not run this demo again after the reset.

## Daily development

### Article context API

Send an anonymous JSON POST to `/retrieval/articles` on the API origin. In Postman select **Body → raw → JSON** and use the following body.

```json
{"question": "ما الفرق بين منه وفيه؟"}
```

A live request can incur an embedding charge and save the question. Configure the provider, active embedding model and `APP_PUBLIC_ORIGIN` first. History uses [migration b2d9495ec610](migrations/versions/b2d9495ec610_retrieval_resource_outcomes.py). Existing active complete generations must match the selected model to return passages.

- **200** returns a list in rank order. Higher cosine score and lower L2 distance mean a closer match. Follow `chunk_url` for the highlighted passage and use the reader to open the article. No matches returns `[]`.
- **422** rejects an invalid question or extra fields. Send one nonblank string of at most 8,192 characters within the model token limit.
- **503** indicates retrieval is unavailable. A history write failure alone does not change the response.

For local Step 13 MCP verification, discover `article_context` at `/mcp/` and submit the same question. Each item in `structuredContent.results` contains only `source_type`, `title`, `content`, `section`, `score` and `chunk_url`. The Arabic text gives the result count or empty state. Check that rendered answers link only passages used, with the supplied URL and a label combining the title and a summary of at most ten words. Production retains the earlier contract until the combined Steps 13–14 release.

### Retrieval settings

Edit these API settings in `.env`. After changing them, run `dev up -d --no-deps --force-recreate api` with PostgreSQL and Redis already running. A restart alone retains the old container environment. The worker does not perform question retrieval.

| Variable | B24 default | Meaning |
| --- | ---: | --- |
| `APP_RETRIEVAL_CANDIDATE_LIMIT` | 24 | Eligible passages fetched before selection |
| `APP_RETRIEVAL_TOP_N_CHUNKS` | 8 | Maximum passages returned |
| `APP_RETRIEVAL_PER_ARTICLE` | 3 | Maximum passages from one article |
| `APP_RETRIEVAL_TOKEN_BUDGET` | 6800 | Total stored token counts, including titles and sections |
| `APP_RETRIEVAL_MIN_SIMILARITY` | 0.35 | Inclusive minimum cosine similarity before rounding |

Use integers satisfying `1 <= per_article <= top_n_chunks <= candidate_limit <= 100`, a token budget of 1–100,000 and a finite similarity between −1 and 1. Invalid values fail settings validation. See the [B24 validation](docs/step_10/retrieval_b24_validation.md) for the rationale and limitations. The API and ingestion worker share `APP_ACTIVE_EMBEDDING_MODEL`.

### Development dashboard access

The [development override](compose.dev.yaml) starts `cloudflared` after the API becomes healthy. It publishes no host ports. Use a dedicated development tunnel and hostname, separate from EC2. Route that hostname to `http://api:8000` on the Compose network. Set `DEV_TUNNEL_TOKEN` in the local ignored `.env` and set `APP_PUBLIC_ORIGIN` to the exact HTTPS browser origin, without a trailing slash. Keep the production token and hostname separate. Configure access protection before exposing the development dashboard.

Run `dev up -d --wait` after changes. Check `dev ps -a api cloudflared` and verify `/health` through the development hostname. A mismatched login origin can return 403. For an internal run without a tunnel, start only `dev up -d --wait api worker` on an initialized database. This does not stop a connector already running. The API reloads on source changes. The worker runs separately.

Open `/articles/64` without cookies to read the mirrored article with IOQS upstream ID 64. A missing or unprepared article returns 404. A soft-deleted article returns 410. The protected `/diagnostics/articles/{article_id}` still uses the local ID.

Open `/diagnostics/ingestion/jobs` on the chosen origin. A signed-out browser receives a 303 to `/login`. The public landing page at `/` links to the protected jobs page. Open `/search` for a blank form. Submitting from the homepage or search page runs live retrieval, incurs provider usage and can save a question. See [API prerequisites](#article-context-api). Only the standalone reader at `/preview/article#chunk-2` still shows fixed examples. After operator sign-in, expect the jobs page. Keep the tunnel token private. For [ChatGPT integration](docs/master_plan.md#11-stateless-mcp-server-and-chatgpt-connection), use the dedicated MCP path on the same hostname. Verify anonymous MCP and citation access separately from authenticated dashboard and management access.

### Start an initialized app

```bash
dev up -d --wait
dev ps
```

The development worker mounts source files but does not reload them automatically. Run `dev restart worker` after worker code changes. Allow up to 11 minutes for graceful shutdown.

### Follow logs

Press Ctrl+C to stop following logs. The containers keep running.

```bash
dev logs --tail=100 -f api worker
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

### Format the full Python codebase

Black is the default Python formatter. After every code change, run this from the repository root, including after edits to tests, migrations or scripts.

```bash
black .
```

The dot selects the whole repository using Black’s normal exclusions. If Black is unavailable on your PATH, install it with `.venv/bin/python -m pip install black` and run `.venv/bin/python -m black .`. Review the diff before updating maps and running tests. Formatting can move source lines referenced by the ingestion map.

### Run the full suite

```bash
.venv/bin/python -m pytest
```

The full suite includes `src/ingestion/tests/worker/`. Worker delivery tests use disposable PostgreSQL and an in-memory Dramatiq broker. They require Docker and leave the application queue untouched.

Pytest creates uniquely named Compose projects with disposable credentials and volumes. Runtime checks start the API, worker, PostgreSQL and Redis without publishing ports. The API container checks its cached broker against `redis:6379` by sending, consuming and acknowledging a synthetic message on a disposable queue. The broker uses `APP_REDIS_CONNECT_TIMEOUT_SECONDS` (default 3) and `APP_REDIS_SOCKET_TIMEOUT_SECONDS` (default 5). Storage tests share one disposable PostgreSQL server on a Docker-assigned loopback port. Pytest verifies migrations and seeds once per session, then clones the verified database for each module and drops the copy after use. The populated registry migration test still builds its own database. The suite removes its projects and volumes afterward.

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

## Frontend assets

Run these commands from the repository root before building a release image or after changing frontend dependencies.

```bash
npm ci
npm run build
```

| Source | Build command | Browser URL |
| --- | --- | --- |
| `assets/css/app.css` and classes in `src/**/*.html` | `npm run build:css` | `/static/css/app.css` |
| Public scripts, illustrations and Amiri | `npm run build:public` | `/static/js/public.js`, `/static/images/` and `/static/fonts/` |
| HTMX | `npm run build:htmx` | `/static/js/htmx.min.js` |
| Alpine.js and Tajawal | `npm run build:dashboard` | `/static/js/alpine.min.js` and `/static/fonts/` files |

Edit the CSS source and rebuild after template class or theme changes. The development bind mount exposes `src/static/` immediately. Refresh the page after rebuilding. The current Dockerfile copies the generated files with `src/`, so build them before building the image. Node.js is only needed at build time.

### CSS and JavaScript cache busting

Use the shared [base layout](src/core/templates/layouts/base.html) macro `{{ asset_url('js/public.js') }}` for every local stylesheet and script. Pass a fixed path relative to `src/static/`. Each full page render appends the compiled file’s modification time in nanoseconds, for example `/static/js/public.js?v=1798119677299374307`. This covers app.css, HTMX, Alpine.js and public.js. A build that rewrites a file can change its timestamp even if its content is identical.

After building, reload the full page to get the new URLs. An HTMX fragment swap leaves the current document head in place. Check that the rebuilt file’s `v` changed and that the CDN includes query parameters in its cache key. Fonts and images keep their existing URLs.

## Login styling and configuration

From the repository root, generate an administrator password hash in an interactive terminal.

```bash
.venv/bin/python -m src.auth.commands.hash_password
```

Enter the password twice at the hidden prompts. Replace the existing `ADMIN_PASSWORD_HASH` assignment in `.env` with the printed line, including its single quotes. Keep the raw password out of environment files. The command changes no files. Recreate the API to load the updated hash.

See [Frontend assets](#frontend-assets) for build commands and public URLs.

Configure `ADMIN_EMAIL`, a single-quoted Argon2id `ADMIN_PASSWORD_HASH` and `SESSION_TTL_SECONDS` (default 86400) independently of `APP_AUTHORIZATION_SECRET`. Open /login after restarting the API. Missing credentials or unavailable Redis return 503. Set `APP_PUBLIC_ORIGIN` to the exact browser origin, including scheme and any non-default port, without a path or trailing slash. Use the [development hostname](#development-dashboard-access) for the development stack. Recreate the API after changes. A supplied Origin must match and every submission needs a valid CSRF token. IP throttling defaults to off. Before external exposure, configure trusted client addresses and set `APP_IP_RATE_LIMIT_ENABLED=true` or enforce equivalent proxy limits. When enabled, `APP_LOGIN_MAX_ATTEMPTS` (5) and `APP_LOGIN_WINDOW_SECONDS` (60) control the fixed window per client address. Use positive integers. Successful login opens the protected job list at `/diagnostics/ingestion/jobs`. Use **Log out** in the header to revoke the session and return to login. Use either client below for ingestion management.

### Start from the dashboard

Open **Ingestion jobs**. The active article job remains visible while you browse older pages. **Refresh** keeps the page. The sidebar or mobile menu returns to the newest jobs. The list never polls. A saved RUNNING status cannot confirm worker availability.

Open a job ID to see its saved progress immediately. Queued and running details refresh every 30 seconds while the tab is visible and the window has focus. Set `APP_INGESTION_DASHBOARD_POLL_SECONDS` to a positive integer to change the interval. **Apply** updates the item filters. Automatic refresh keeps the applied filters and item page. It stops when the job finishes or the session expires. Use **Refresh** for a manual read and **Back to jobs** to return to the same history page.

Use **Job items** to filter by group, failed phase or exact upstream ID. Failure counts always cover the entire job. **Current article data** describes records that still match both saved IDs. Generations, chunks and vectors can change after the run, so their counts cannot establish how much this job produced.

For an unstarted queued article job, check **Recover delivery** for the earliest eligible UTC time. Queue age alone cannot establish that a message was lost. Choose **Recover delivery**, verify the job ID and saved mode, then confirm to republish that same ID. The cooldown starts when PostgreSQL accepts the request, even if publication fails. Choose **Refresh job** to review the saved state before considering another attempt.

Choose **Cancel job** to stop queued work immediately or request that running work stop at the next safe checkpoint. Committed work stays saved. Use **Refresh job** to check the original job until its status is final.

On a failed article job, **Start replacement** creates a new job in the same mode when no other article job is active. Verify the original ID and saved mode before confirming. **Open replacement** opens the new ID even if dispatch was rejected or uncertain. Check delivery on that new job before another action. The failed job keeps its history.

Before starting, follow [first setup](#first-setup) for an empty database or [upgrade](#upgrade-an-existing-database) for an existing one. Verify migrations, system model seeds and `dev ps -a`. The API, PostgreSQL and Redis must be healthy and the worker running. Sync needs IOQS access. Chunking needs the configured registry entry. Set `APP_OPENAI_API_KEY` on the worker before sending embedding requests. Embed and Full can incur provider costs. Never use the development corpus for failure simulations.

Choose **Start ingestion**, select one card and press **Continue**. Review the highlighted phases and provider use. **Change mode** keeps the selection. **Cancel** sends nothing. Only the final **Start ingestion** submits the request.

| Card | JSON request body | Planned phases |
| --- | --- | --- |
| Sync | `{"mode":"sync_only"}` | Sync |
| Prepare | `{"mode":"prepare_only"}` | Sync → Prepare |
| Chunk | `{"mode":"chunk_only"}` | Sync → Prepare → Chunk |
| Embed | `{"mode":"embed_only"}` | Embed local chunks |
| Full | `{"mode":"full"}` | Sync → Prepare → Chunk → Embed |

Choose **Refresh jobs** after reading the result. Acceptance confirms publication. Execution continues separately. A failed or uncertain publication can still leave a saved job. Keep its ID and check the list before retrying. The dashboard never resubmits automatically.

### Management requests

In Postman set one `Authorization` header to the raw `APP_AUTHORIZATION_SECRET` value, without a Bearer prefix. Keep the value in a private variable. This path skips session lookup and CSRF. Broker operations still need Redis.

| POST path | Body |
| --- | --- |
| `/ingestion/articles` | JSON such as `{"mode":"sync_only"}` |
| `/ingestion/articles/jobs/42/recover` | None |
| `/ingestion/articles/jobs/42/cancel` | None |
| `/ingestion/articles/jobs/42/replace` | None |
| `/ingestion/articles/jobs/42/repair` | `{"worker_stopped":true}` only after [confirmed termination](#repair-an-abandoned-job) |

Keep `APP_IOQS_PAGE_SIZE` consistent across the API and worker while any article job is QUEUED or RUNNING. Change it only when both are idle. A mismatch at synchronization fails the job before the first IOQS request. Correct the configuration before replacement.

Replace 42 with the intended job ID. Recovery, cancellation and replacement take no query parameters. Replace only a FAILED article job. The server copies its mode into a new job. Use the new job_id returned by 202 or detail.job_id on dispatch failure (503) for subsequent actions. A 409 means the target is ineligible or ingestion is busy. Enqueue creates durable work even if publication fails. The worker starts by default and can consume queued jobs immediately. Check process availability with `dev ps -a worker` independently of the saved job status. Use an isolated Compose project for worker checks. Never use /recover for RUNNING jobs. Follow the [repair procedure](#repair-an-abandoned-job) for abandoned RUNNING jobs. The 60-second grace and cooldown settings apply only to delivery recovery. Remove the obsolete APP_INGESTION_RETRY_DELAY_SECONDS entry from older local configurations.

For browser use, sign in at `/login`. The browser sends the HttpOnly session cookie automatically. Copy the readable `admin_csrf` cookie into the `X-CSRF-Token` header on same-origin mutations. For example, run this in the signed-in site's browser console to log out.

```js
const csrf = document.cookie.split("; ").find(c => c.startsWith("admin_csrf="))?.split("=")[1];
if (!csrf) throw new Error("Sign in first");
await fetch("/logout", { method: "POST", headers: { "X-CSRF-Token": csrf } });
```

Logout requires the cookie session even for API clients. Expect 204 after revocation. A 503 during logout means revocation is unconfirmed. Retry when Redis is available.

### Dashboard actions

Open **Actions** at `/diagnostics/actions` from the sidebar or mobile menu. **Start ingestion** opens the same five-mode picker and confirmation as the jobs list. Use **Refresh jobs** after submission to check the saved result. A queued or running job disables starting and both resets. Follow its job link to inspect progress and refresh Actions when it finishes. **Log out** revokes the current session without cancelling jobs. The header logout remains available.

### Article index maintenance

Both actions permanently remove article chunks and embeddings. Existing passage links lose their saved content and search remains unavailable until new generations publish. Back up data you need, verify the target environment and wait for active ingestion to finish. Original articles, generation metadata, job history and retrieval records remain.

Open **Actions → Danger zone** or **Ingestion jobs → Index maintenance**. Choose one scope and type `RESET` in its dialog. For Postman use the management header and send JSON `{"confirmation":"RESET"}` to the corresponding POST route.

| Action | Route | Next manual action |
|---|---|---|
| Reset chunks | `/ingestion/articles/reset-chunks` | Keep cleaned HTML. Run Chunk, inspect the new passages, then run Embed. |
| Reset cleaned HTML | `/ingestion/articles/reset-cleaned-html` | Clear sanitized HTML. Run Prepare to recheck all live articles including skipped rows, then Chunk and Embed. |

Check the committed deletion counts. Neither action starts a job. Full can run the entire pipeline when ready. A 409 means ingestion is active. If the response is lost, inspect the articles dashboard before retrying.

### Repair an abandoned job

Only a technical administrator can confirm that execution has stopped. Elapsed time, a frozen counter or a lost browser connection cannot establish this. Prefer **Cancel job** for live work.

1. Identify the deployment and the RUNNING article job on **Ingestion jobs**. Record its ID, mode, phase and pending cancellation. Keep the API, Redis and PostgreSQL available. In development, use the [shell helpers](#shell-helpers) on the worker host.

   ```bash
   dev stop worker
   dev ps -a worker
   ```

2. Wait for shutdown. Confirm the intended container is **Exited** and no other worker can still execute this job. If uncertain, stop here. Keep the worker stopped. Refresh the jobs list and recheck the ID and RUNNING status. A graceful shutdown may already have completed the job.
3. Use **one** method after the administrator confirms termination. On the active card choose **Repair abandoned job**, verify the ID and mode and select **Yes, repair job**. This button attests to termination. Alternatively, in Postman use the management header above and POST `/ingestion/articles/jobs/42/repair` with `Content-Type: application/json` and `{"worker_stopped":true}`, substituting the verified ID.
4. Expect HTTP 200 with the same ID and status `failed` or, for pending cancellation, `cancelled`. Refresh and open that job to verify the finish time, preserved history and cancellation timestamps where applicable. A 409 means the job is ineligible. A 422 means the request is invalid. For any uncertain outcome read the saved status before taking further action. Repair never publishes.
5. Once the terminal state is verified, restart the worker and confirm it is running.

   ```bash
   dev start worker
   dev ps -a worker
   ```

6. Only if a failed job needs another attempt, separately confirm **Start replacement** on its detail page or POST to its `/replace` path with no body. Monitor the new ID. A new inventory starts at page one and eligible committed article work is reused. A cancelled job cannot be replaced through this endpoint.

### Private retrieval history and manual cleanup

Apply [migration b2d9495ec610](migrations/versions/b2d9495ec610_retrieval_resource_outcomes.py) through the [existing database upgrade](#upgrade-an-existing-database) before opening **Retrieval history** at `/diagnostics/retrieval/history`. Validated submissions to `POST /search` and `POST /retrieval/articles` use the public and API channels respectively. Each validated MCP question uses the MCP channel. Recording is best effort. Opening a page or following a citation does not record a question.

Sign in and select **View** to inspect the submitted question, channel, outcome and saved order. The current title or passage may have changed or disappeared. Keep questions private. To exercise the screens with isolated examples, run `.venv/bin/python -m pytest -q --tb=short src/retrieval/tests/storage/test_history.py`.

There is no automatic expiration. For operator-approved cleanup, confirm the intended deployment, database and cutoff first. From the [development shell](#shell-helpers) open an interactive session:

```bash
dev exec postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Replace the example UTC cutoff. Review the database identity and candidate count before deleting. This dry run rolls back.

```sql
SELECT current_database(), current_user;
BEGIN ISOLATION LEVEL REPEATABLE READ;
\set cutoff '2026-01-01 00:00:00+00'
SELECT count(*) FROM retrieval_history WHERE created_at < :'cutoff'::timestamptz;
DELETE FROM retrieval_history WHERE created_at < :'cutoff'::timestamptz;
ROLLBACK;
```

For permanent removal repeat the transaction with the approved cutoff, check the affected count and use `COMMIT;` instead of `ROLLBACK;`. Recheck the count and refresh the list. This deletes only diagnostic records.
