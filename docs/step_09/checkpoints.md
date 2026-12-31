# Step 9 checkpoint plan

**Rule 1 — Simplicity comes first.** Choose the smallest implementation that supports the normal workflow and protects access and committed data. Defer rare conflicts to manual repair. Avoid speculative infrastructure, schema changes and automation. Raise only blocking decisions or serious risks.

Implement background article ingestion in the [approved walkthrough order](../master_plan.md#9-implement-background-execution-recovery-and-the-manual-trigger). Track status and evidence in [Step 9 progress](progress.md). See the [recovery contract](../spec.md#61-scheduling-jobs-and-recovery), [article scan rules](../spec.md#62-first-release-article-scan) and [job schema](../erd.dbml).

Step 8 verified the inline pipeline. The [inline test helper](../../src/ingestion/tests/helpers.py) preserves that coverage. Production uses the [Dramatiq worker](../../src/ingestion/workers/worker.py). [synchronize_articles()](../../src/articles/services/synchronization.py) currently rejects a partially committed scan. Reuse the job for pre-start delivery recovery only. Repair abandoned jobs before replacement.

Run focused checkpoint tests and essential safety checks in Step 9. Complete comprehensive integration, interruption and regression checks within 9.13 before closing Step 9. References inside accepted checkpoints retain their historical numbering.

## 9.1 Protected FastAPI entry point

- Start at route registration. Register the protected POST enqueue route in development and production. Require encrypted transport through to the production origin.
- The initial global header guard was verified in 9.1. Replace it in 9.2F.4D–G under the [administrator session contract](../spec.md#administrator-sessions-and-public-access). Keep the existing guard active until the private router dependency is ready.
- Validate the mode before creating work. Return an acceptance response with a durable job ID without waiting for ingestion. Define how the caller sees an overlapping request or failed enqueue.
- Trace a request with numbered TODOs through job admission, dispatch and response. Follow each dependency in order.

| Requested mode | Passes in order |
| --- | --- |
| `full` | Synchronize → prepare → chunk → embed |
| `sync_only` | Synchronize |
| `prepare_only` | Synchronize → prepare |
| `chunk_only` | Synchronize → prepare → chunk |
| `embed_only` | Embed compatible local chunks |

**Review** — In both environments a valid header or session with CSRF allows enqueueing. Missing, wrong or unconfigured credentials create no job or message. An omitted body or missing, null or invalid mode returns 422 without creating a job or message. Full ingestion requires an explicit `{"mode":"full"}`. The request never performs IOQS or embedding work.

## 9.2 Durable admission and Redis dispatch

Read all ingestion timing from [Settings](../spec.md#background-task-timing). Intervals in the following checkpoints are defaults. Share the configured values between the API, worker and dashboard.

- Reuse job admission to persist the article identity, mode, initial phase and scan settings before dispatch. Keep overlapping requests from starting parallel scans.
- Place the dispatcher in `src/ingestion/services/dispatch.py`. Import the dispatcher and its error types directly in the article route. Keep broker configuration, connections and error translation in the dispatch module. Handle definite rejection separately from uncertain delivery after commit.
- Use `get_ingestion_broker()` and the shared `INGESTION_QUEUE_NAME` (`ingestion`) for all resources. Publish the committed job ID to `ARTICLE_ACTOR_NAME` (`ingest_article`) in Step 9. Define recovery for a crash between commit and publish, an ambiguous publish result and Redis unavailability. Keep PostgreSQL authoritative.
- **9.2F.2** Start at `POST /ingestion/articles/jobs/{job_id}/recover`. Use the private ingestion router guard and look up the requested article job ID. Check queued status, zero attempts, absent start and finish timestamps and the inclusive 60-second grace cutoff. Defer automatic candidate discovery to Steps 27–28.
- **9.2F.3** Add the ERD job fields and reversible migration before using them. Persist publication attempts, last dispatch time and outcome, recovery count and last recovery time. Include both cancellation timestamps and CANCELLED. Preserve existing history.
- **9.2F.4** Lock and recheck the selected job. Enforce a durable 60-second cooldown without a manual delivery cap. Republish the same ID and guard against late results. Never recover RUNNING jobs here. No automatic sweep.

### Session migration

9.2F.5A was applied after 9.2F.4C under the existing header guard. The completed session cutover and access checks include cancellation. Review each batch separately and run focused checks only.

- **9.2F.4D — Static login page.** Write the complete styled `src/auth/templates/screens/login.html` directly. Extend auth/templates/layouts/layout.html through the shared core shell with interactive assets disabled. The initial dashboard placeholder was superseded by the shared shell after 4G. Inherit the emerald theme, use daisyUI components and semantic colors, and use Tailwind for layout. Show email, password, submit and a fictional generic error. Preview the inert page at public GET /login before adding live data or interactions.
- **9.2F.4E — Login and session creation.** Extend the public GET preview and wire POST `/login`, settings, example environment and Compose. Verify password hashing, login CSRF, throttling, generic failures, fresh Redis sessions, cookie flags and safe local return paths. The header dependency and local stylesheet are in place. Verify actual throttling, session creation, TTL and outages with disposable Redis before closing this checkpoint.
- **9.2F.4F — Private routers.** Wire Redis sessions, logout and conditional CSRF. Keep APP_AUTHORIZATION_SECRET for shared actions and diagnostic APIs. Require cookies for pages and polling fragments. Document both clients in commands.md.
- **9.2F.4G — Focused access checks.** Verify anonymous and expired access, logout, rotation, Redis failure, invalid CSRF, valid header access without Redis, independent configuration, rejection of header-only page access and authorized enqueue, recovery and cancellation in both environments. Assert denied requests do no job or broker work. Check page, HTMX and API responses as routes land. Verify public GET and POST behavior with test routes until the real RAG and MCP routes exist.

### Cancellation and replacement

- **9.2F.5A** Protect `POST /ingestion/articles/jobs/{job_id}/cancel` with the existing header guard until the router and CSRF cutover. Cancel queued jobs immediately. Record running cancellation requests for 9.4. Preserve terminal history.
- **9.2F.5B** Use `POST /ingestion/articles/jobs/{job_id}/replace` with no body or query. Reuse the FAILED article job’s mode through normal admission and verify separate histories.
- Redis uses append-only persistence. The producer waits for publication acknowledgement without automatic retries. Consumer acknowledgement and redelivery belong to 9.3–9.4.

**Review** — Trace both a lost message and a duplicate message for job 42. Recovery can find the original job without creating another history.

## 9.3 Article worker entry point and Compose

- Disable automatic execution retries on the Dramatiq actor with `max_retries=0`. Configure acknowledgement and guard against duplicate delivery. Share worker startup, actor registration, resource-scoped claims and cleanup across articles, future tags and verse explanations. Keep processing in resource-specific handlers. Enable only the article actor in Step 9. Bind the actor to its expected resource. Reject a mismatched job before mutation and pass the claimed job to the matching handler. Keep article phase logic out of worker startup. Ignore terminal deliveries. Keep worker lifecycle and generic orchestration separate from article operations.
- Run one Compose worker process with one thread. Use normal Dramatiq shutdown and a Compose stop grace period without custom signal handlers. After forced termination, confirm the worker has stopped before manual repair. Bound external calls, omit overall deadlines and stall detection, and leave abandoned jobs for manual repair after restart. Scope async resources to their execution lifetime and close them on cancellation and failure. Use safe diagnostics keyed by job ID.
- Keep exclusive admission. Atomically claim the named article job with one PostgreSQL UPDATE matching QUEUED, attempts=0 and absent start, finish and cancellation timestamps. Set RUNNING, started_at and attempts=1 together. Only the worker receiving the returned row may execute after commit. A zero-row result ends delivery without work.

**Review** — Race two deliveries for job 42. Exactly one claim succeeds. Missing, foreign, cancelled, running and terminal targets never start.

## 9.4 Coordinator execution and interrupted scan safety

Use one coordinator for phase order, cancellation checks and job outcomes. Delegate synchronization, record selection, processing and storage to the article handler. Reuse the current phase functions and preserve their transaction boundaries, including synchronization’s own phase transition. Defer generic content types and additional resource handlers until a second resource needs them.

- Dramatiq delivers only the job ID to `ingest_article()`. The worker calls `process_delivery()`, then `handle_delivery()`. Only a successful, committed claim reaches `execute_ingestion()` with the existing job ID and saved mode. Duplicate deliveries return without running phases. In every processing write transaction lock and verify the job ID, resource, RUNNING status and expected phase. Reject stale writes, including deletion, activation, failure and completion.
- Resume only requested passes. Advance after bounded work is durably accounted for. Resume unfinished articles from stored milestones, including unchanged articles and partial builds.
- Mark the first job-level failure FAILED with finished_at. Preserve individual article failures and continue other articles. Never retry or resume a started job ID.
- Check cancellation at existing safe boundaries between pages, articles, batches and phases. Finish the current atomic operation first. On cancellation set CANCELLED, cancelled_at and finished_at together. If shutdown leaves a RUNNING job, use 9.12 after confirmed termination.
- Preserve committed work in every phase. After abandonment, repair before manual replacement.
- Preserve atomic page commits, original actions and titles. Reject duplicate or inconsistent coverage and empty inventories. Allow missing-record deletion only after verified complete coverage.
- Keep synchronization failure from starting later passes. Preserve completed coverage when later processing fails.

**Review** — Compare inline and claimed execution for the same mode. Verify identical phase order, one job per run and no duplicate transitions. Interrupt after page 1. Verify no deletion or indexing on the old job. Interrupt chunking and verify redelivery cannot resume that ID. Replacement starts the saved mode from its first phase and reuses eligible article milestones. EMBED_ONLY stays local.

Continue directly to 9.8. The numbering gap is intentional.

## 9.8 Private job list and start action

Reuse the English LTR dashboard and preserve the Articles navigation entry. Isolate Arabic data with RTL direction. The [article dashboard](../spec.md#read-only-article-dashboard) is separate from job monitoring.

Replace the placeholder directly in `src/ingestion/templates/screens/jobs.html` with the complete static page. Preserve the protected jobs_page route, page_title and shared dashboard layout. Keep the existing sidebar and logout working. Use fictional data and inert controls for the new list content. Include active work, recent jobs, mode, resource, status, phase, attempt, timestamps, elapsed time, failure counts and links to details. Show an empty queue example and avoid inferring worker availability from queue state.

**Review** — Review the list content before adding data bindings or job interactions. Rebuild CSS and check desktop and mobile layouts. Show 20 jobs per page newest first and a static start dialog with explicit mode selection and no credential field. Link to job detail.

After static review, extend `jobs_page` in `src/ingestion/routes/dashboard.py` at `/diagnostics/ingestion/jobs`. Keep the cookie dependency. Query committed PostgreSQL rows with bounded pagination. Refresh manually without polling. Wire explicit-mode start using the existing JSON route, reusable confirmation, duplicate submission protection and the logout button’s `admin_csrf` to `X-CSRF-Token` pattern. Recheck eligibility server-side. Show a sanitized result, then reload or redirect to the relevant job page. Preserve the saved job ID on unconfirmed publication.

**Review** — Verify session enforcement, safe rendering, pagination and start outcomes before 9.9.

**9.8 implementation reference** — The [jobs screen](../../src/ingestion/templates/screens/jobs.html) owns Alpine state and composes active work, history and shared field helpers. The picker and mode summary use the production phase plans. The [confirmation form](../../src/ingestion/templates/components/confirmation.html) owns the HTMX POST, CSRF header and duplicate guard. The [submission script](../../src/ingestion/templates/components/job_submission.html) encodes the mode as JSON and handles sanitized results. Starting ingestion submits only the hidden mode field. Active work and history now link to the selected job with the list page preserved.

## 9.9 Private job detail and actions

Deliver `src/ingestion/templates/screens/job_detail.html` inside the same dashboard layout with its own page_title. Review the static template before integration. Show job 42 running, then illustrate success, completion with item failures, manual replacement, interrupted execution and terminal failure using clearly labeled examples.

- Show reusable static confirmation dialogs for recovery, cancellation and starting a replacement with the previous mode. Show eligibility, pending, accepted and failed states.
- Follow the [dashboard field list](../spec.md#background-job-monitoring). Include job identity, mode, phase, model pin, timing, attempts, dispatch and recovery details.
- Show all four phase indicators, inventory coverage, committed pages, mirror outcomes and attributable processing counts. Distinguish current data from job history.
- Build the timeline only from stored timestamps. Distinguish latest dispatch and recovery from full history.
- Separate job failures from failed items. Filter by failed phase and upstream ID. Include safe evidence, unavailable detail and eligible actions.

**Review** — A reader can tell what committed, which phase is recorded, what failed and what is unknown. No fabricated percentages or implied success from missing evidence.

After static review, add cookie-protected GET routes at `/diagnostics/ingestion/jobs/{job_id}` and its `/progress` fragment. Read committed PostgreSQL data with bounded queries. Derive committed scan pages from `next_page - 1`. Mark EMBED_ONLY inventory inapplicable. Keep historical outcomes independent of later mirror changes. Show exact counts and percentages only with reliable totals. Omit an overall percentage without reliable phase weights. Paginate failures, filter by failed phase and search by upstream ID. Leave content investigation to Steps 13–14. Load detail immediately. Poll only QUEUED and RUNNING job details with HTMX every 30 seconds by default, configured through `APP_INGESTION_DASHBOARD_POLL_SECONDS`. Avoid overlapping requests. Stop on session expiry or after rendering a terminal result. Refresh the list manually or after actions.

Wire recovery, cancellation and replacement through existing JSON routes with the same confirmation and CSRF handling as 9.8. Keep dialogs outside polling swaps. Show a sanitized result, then reload or redirect to the relevant job page. Preserve the saved job ID on unconfirmed publication.

**Review** — Compare counts with committed rows. Check session expiry, terminal polling shutdown, safe escaping and isolation between jobs. Exclude raw errors, credentials, private content and internal infrastructure identifiers.

**9.9 implementation reference** — [Detail and progress](../../src/ingestion/routes/dashboard.py) render the same read-only PostgreSQL snapshot. [Job detail](../../src/ingestion/repositories/dashboard_detail.py), [inventory counts](../../src/ingestion/repositories/dashboard_inventory.py), [current article data](../../src/ingestion/repositories/dashboard_processing.py) and [filtered items](../../src/ingestion/repositories/dashboard_items.py) have separate scopes. The [detail body](../../src/ingestion/templates/partials/job_detail.html) refreshes active evidence and [action cards](../../src/ingestion/templates/components/job_actions.html) using [eligibility rules](../../src/ingestion/services/job_actions.py). The [confirmation dialogs](../../src/ingestion/templates/components/confirm_job_actions.html) stay outside refresh and filter swaps. Only start sends JSON. Recovery, cancellation and replacement send the ID in the path with session CSRF and an empty body.

## 9.12 Manual repair of an abandoned job

Stop the worker and confirm termination before manual repair. Elapsed time alone is insufficient. Lock and recheck the named RUNNING article job. Preserve committed work and history. Honor pending cancellation as CANCELLED, otherwise set FAILED. Record terminal timestamps. Repair never publishes. Restart the worker and separately confirm replacement of a failed job using /replace. Share the protected repair action between Postman and the dashboard using existing management access rules.

Use the [operating procedure](../../commands.md#repair-an-abandoned-job). The active running card on the manually refreshed list uses one explicit confirmation button. The operator verifies termination independently.

**Review** — Verify the single repair action through both clients. Confirm unauthorized or stale requests leave state unchanged and committed work is preserved.

## 9.13 Complete the entry point and hand off

- Revisit the route and worker from request through terminal state. Resolve outstanding TODOs and document prerequisites, Compose startup, all five mode examples, status checks and recovery in [commands.md](../../commands.md).
- Review the final staged implementation, maps and [open issues](../current_step_issues.md). Record completion in [project progress](../progress.md) only after all blockers are resolved.
- Verify every Step 9 feature against the checks below. Record the full regression and integration results before marking Step 9 complete. Hand off to [Step 10 retrieval](../master_plan.md#10-public-search-question-api-and-private-history) only after all required checks pass.

### Step 9 acceptance checks

Verify [configured timing](../spec.md#background-task-timing) overrides and default 60-second eligibility and cooldown boundaries across restarts, unlimited manual delivery recovery, concurrent requests, cancellation before pickup and during atomic work, and separate replacement histories. Verify that the first job-level error ends execution, no delayed retry is published, duplicate deliveries are ignored and only manual replacement creates a new job. Race two deliveries and verify one claim. Check graceful shutdown, no startup sweep, no automatic takeover and manual repair only after confirmed termination.

Exercise the real jobs route, session expiry, responsive navigation and logout with locally built assets. Test login throttling, session expiry, revocation, cookie flags, CSRF, redirects, private API denial, session store outages and public access without cookies. Verify reusable confirmation dialogs for all management actions without credential prompts, explicit mode selection, 20-row pagination, phase indicators, failure filters and configurable polling. Test direct and dashboard recovery of the same job, invalid credentials, stale eligibility, duplicate clicks, and redaction of credentials in logs and rendered content. Verify private pages and fragments, redaction, progress accuracy, manual list refresh, active-only detail polling, job isolation, missing evidence, timestamp ordering, polling and terminal polling shutdown with a fixture worker in Compose.

Test interruption at each boundary and chunk_only followed by embed_only without another IOQS request. Verify direct full ingestion and two consecutive sync-only runs followed by full ingestion using deterministic IOQS fixtures, mocked embeddings and disposable PostgreSQL. Check distinct job histories, terminal timestamps, no OpenAI calls during sync-only, unfinished items on unchanged articles, latest-version indexing, deletion safeguards, no duplicate generations and no overlapping jobs. Check migration upgrade, downgrade and schema drift.

Verify the article task rejects a job for another resource before writes and leaves unrelated jobs and checkpoints untouched. Verify all five explicit manual modes, rejection of missing bodies and missing or invalid modes before admission, the inline full default and recovery without unintended indexing. Add tests for enqueue behavior, job status and counters, duplicate delivery, overlapping scans, abandoned jobs, protected repair, and manual replacement after the mirror write. Verify failed builds are picked up independently of article timestamps and that both development and production accept valid authorized enqueue requests and reject requests lacking either valid credential and cookie mutations lacking valid CSRF before job creation or dispatch. Run a worker integration check using PostgreSQL and Redis.

Interrupt synchronization after a committed page. Verify preserved history, no deletion or indexing on the incomplete job and a fresh scan from page 1 after repair and replacement. Interrupt local processing and verify the old ID cannot restart. A new job reuses eligible article milestones. Verify late results cannot modify terminal jobs.

## Checkpoint workflow

Follow the [discussion roles and review process](../../AGENTS.md#checkpoint-workflow). Before each batch, read open issues, review staged and unstaged changes and inspect new files. Review the ingestion map generator and template, regenerate the map and run its `--check` verification. Keep planned calls distinct from implemented ones. Validate affected code map entries.

The temporary discussion pauses for review after each direct edit batch and leaves the checkpoint unstaged. The main discussion independently reviews the diff, summarizes the implementation in the [progress log](progress.md), reviews affected documentation and updates it for changes in implementation, verification or decisions. Adapt the next checkpoint to the reviewed code.

After requested staging, confirm `git diff --exit-code` succeeds and `git ls-files --others --exclude-standard` returns nothing in an otherwise clean checkout. Preserve and report unrelated changes. Use the resulting index as the next checkpoint baseline.
