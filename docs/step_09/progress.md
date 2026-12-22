# Step 9 progress

[Checkpoint plan](checkpoints.md) · [Open issues](../current_step_issues.md) · [Project progress](../progress.md)

**9.4 in progress.** Batches 9.4A–C are user approved. Next planned batch is 9.4D — Cancellation during synchronization.

**2026-12-22 — Approved worker policy.** Simplicity first. See [decisions](../progress.md) and [access rules](../spec.md#administrator-sessions-and-public-access). Retain header access on shared APIs. Claim once and repair abandoned jobs after confirmed termination before manual replacement. The first job-level failure requires manual replacement. No automatic execution retries. Historical proposals below are superseded where they differ.

| Checkpoint | Scope | Status | Completed | Verification |
| --- | --- | --- | --- | --- |
| 9.1 | Protected FastAPI entry point | Complete | 2026-12-20 | Verified authorization, required mode, all five modes and the 202 response schema in development and production. |
| 9.2 | Durable admission and Redis dispatch | Complete | 2026-12-22 | Verified admission, publication, queued recovery, cancellation, access and replacement. |
| 9.3 | Shared worker, atomic claim and Compose | Complete | 2026-12-22 | Article actor and atomic claim verified with isolated handlers. Keep the worker opt-in until 9.4. |
| 9.4 | Coordinator execution and interrupted scan safety | In progress | — | Share phase control across resources and reuse article handlers. Includes former 9.5. Continue to 9.8 after review. |
| 9.8 | Private job list and start action | Pending | — | Static review, PostgreSQL pagination, manual refresh and JSON start. |
| 9.9 | Private job detail and actions | Pending | — | Static review, PostgreSQL detail, active-only polling and management actions. |
| 9.12 | Manual repair action for Postman and the dashboard | Pending | — | Repair abandoned jobs after confirmed termination. |
| 9.13 | Complete the entry point and hand off | Pending | — | — |

## Checkpoint 9.2 batches

| Batch | Scope | Status | Completed | Verification |
| --- | --- | --- | --- | --- |
| 9.2A | Prevent overlapping admission | Complete | 2026-12-20 | Queued and running articles block admission. Other resources remain independent. |
| 9.2B | Persist queued jobs | Complete | 2026-12-20 | Verified queued and inline starts for all five modes in PostgreSQL. |
| 9.2C | Integrate HTTP admission | Complete | 2026-12-20 | Verified commit before simulated dispatch, overlap rejection and failure responses with the saved job ID. |
| 9.2D | Configure Redis and Dramatiq | Complete | 2026-12-20 | Verified broker reuse and synthetic enqueue, consumption and acknowledgement in disposable Redis. |
| 9.2E | Publish committed article job IDs | Complete | 2026-12-20 | Five focused cases passed including a timeout after Redis accepted the message. |
| 9.2F | Handle dispatch failures and recovery | Complete | 2026-12-22 | Verified through 9.2F.5B. |
| 9.2F.4D | Static login page | Complete | 2026-12-21 | Six focused runtime tests passed. Strict Jinja rendering passed for login and the dashboard placeholder. Checked the rendered Arabic login at 320, 390 and 1200 px in Chrome. |
| 9.2F.4E | Login and Redis sessions | Complete | 2026-12-21 | Verified real Redis session creation, expiry, throttling and outage responses. |
| 9.2F.4F | Private routers, CSRF and logout | Complete | 2026-12-21 | 39 focused tests passed in 22.55s, including disposable Redis and PostgreSQL. |
| 9.2F.4G | Focused access checks | Complete | 2026-12-22 | 45 focused tests passed in 22.80s including disposable Redis and PostgreSQL. |
| 9.2F.5A | Cancellation | Complete | 2026-12-21 | Five focused PostgreSQL cases passed under the current header guard. |
| 9.2F.5B | Replacement | Complete | 2026-12-22 | All five modes, separate histories, competing requests and publication outcomes verified. |

## Checkpoint 9.3 batches

Follow the [worker checkpoint](checkpoints.md#93-article-worker-entry-point-and-compose). Apply one row in a single edit batch, run its focused check and provide a short reading guide. Pause for user review and confirmation before the next row. If a row grows beyond one easy review, split it before editing. Use only disposable queues and jobs until 9.4 connects the shared coordinator.

| Batch | Scope | Status | Completed | Verification |
| --- | --- | --- | --- | --- |
| 9.3A | Worker entry point | Complete | 2026-12-22 | Dramatiq CLI import returned the cached ingestion broker with no actors, Redis commands, database engine creation or job service import. |
| 9.3B | Article actor registration | Complete | 2026-12-22 | Verified only `ingest_article` on `ingestion`, one job ID, fixed article resource and rejection of resource overrides. 14 dispatch tests passed. Claim and execution pending. |
| 9.3C | Actor execution limits | Complete | 2026-12-22 | Middleware applied an infinite actor time limit and failed a synthetic delivery without requeueing. Redis, IOQS and embedding timeouts remain configured. 20 tests and 15 subtests passed. |
| 9.3D | Compose worker startup | Complete | 2026-12-22 | Verified both Compose configurations and Dramatiq CLI parsing for one process, one thread and the ingestion queue. Keep the worker profile opt-in until 9.4 connects execution. No live worker started. |
| 9.3E | Graceful shutdown | Complete | 2026-12-22 | Disposable Compose worker started, stopped, restarted and stopped cleanly with exit code 0 both times. Docker confirmed 660 seconds for Dramatiq’s 600-second shutdown timeout plus cleanup. No startup recovery path in the worker. In-flight processing remains pending. |
| 9.3F | Per-delivery resources | Complete | 2026-12-22 | Four simulated deliveries shared one Dramatiq AsyncIO loop with separate engines and session factories. Verified disposal on success, failure and cancellation and loop closure at shutdown. 14 dispatch tests passed. |
| 9.3G | Atomic claim query | Complete | 2026-12-22 | Four focused PostgreSQL checks passed. Verified one UPDATE RETURNING, resource and timestamp guards, rollback and rejection after commit. Worker integration pending. |
| 9.3H | Claim transaction | Complete | 2026-12-22 | Two disposable PostgreSQL checks passed. Verified visibility from another session, saved mode, duplicate rejection and rollback on injected pre-commit failure. Actor wiring pending. |
| 9.3I | Actor handoff | Complete | 2026-12-22 | Disposable PostgreSQL and a Dramatiq stub broker verified one committed CHUNK_ONLY handoff, two acknowledgements, safe diagnostics and no claim without a handler. 15 checks passed including dispatch tests. Coordinator pending in 9.4. |
| 9.3J | Ineligible deliveries | Complete | 2026-12-22 | User verified all 12 cases against disposable PostgreSQL. All acknowledged without row changes or handler calls. |
| 9.3K | Competing deliveries | Complete | 2026-12-22 | User verified two blocked PostgreSQL updates produced one committed handoff. Redelivery preserved the row and did not start another execution. |

Main review · 2026-12-22 · 21 tests and 2 subtests passed across delivery, dispatch, Compose and registry migration. Both Compose configurations resolved to one process, one execution thread and 11 minutes of stop grace. Real execution and shutdown during active work remain unverified.

2026-12-22 · Added permanent tests for actor registration and limits, missing or mismatched handlers, per-delivery cleanup and both Compose worker profiles. The four tests and two subtests passed in 0.84s without starting containers. The full suite passed 273 tests and 21 subtests in 70.53s using `.venv/bin/python -m pytest -q --tb=short`.

## Checkpoint 9.4 batch plan

The batch plan is approved. Follow the [acceptance checks](checkpoints.md#94-coordinator-execution-and-interrupted-scan-safety). Keep the worker profile opt-in through isolated verification.

| Batch | Scope | Status | Completed | Verification |
| --- | --- | --- | --- | --- |
| 9.4A | Trace the claimed job from `handle_delivery()` to the execution body in `run_ingestion()`. Extract shared execution after admission. | User approved | — | 21 existing tests and one temporary PostgreSQL check passed. A claimed SYNC_ONLY job completed with its original ID, one attempt and no second admission. Direct awaits replace shielding at creation, synchronization finalization and phase advancement. Cancellation just after commit can leave a RUNNING job for confirmed-stop repair. All 36 focused checks passed after simplification. Worker wiring remains pending in 9.4G. |
| 9.4B | Separate article operations from shared sequencing. Preserve model pinning, the page-size guard and synchronization’s own transition. | User approved | — | 44 focused tests passed in 23.65s. Use configured page size and direct await. A mismatch fails before IOQS access. HTTP cleanup failure after PREPARE commits can leave a RUNNING job for confirmed-stop repair. |
| 9.4C | Lock and verify the active job for transitions, cancellation and failure. | User approved | — | IngestionCancelled unwinds the transaction before locked finalization. Six temporary cancellation checks passed including standalone scans. One recovery test failed on the first run. All 105 checks passed on rerun in 40.39s. See open issues. |
| 9.4D | Cancellation during synchronization. Start at `execute_ingestion()`, follow `_synchronize_article_inventory()` into `synchronize_articles()`, then trace page fetch, `mirror_page()` and finalization. Include standalone scans. | Pending | — | Cancel before the first fetch and during a page. Finish the current page, retain committed snapshots and stop before the next fetch, missing-record deletion or PREPARE. |
| 9.4E.1 | Cancellation during preparation. Follow `_process_article_phase()` into `prepare_articles()`, then `_prepare_article()` and its persistence paths. | Pending | — | Cancel mid-article. Finish that article, skip the next candidate even in the same batch and never enter CHUNK. |
| 9.4E.2 | Cancellation during chunking. Follow `_process_article_phase()` into `chunk_articles()`, then `_persist_chunk_result()` and generation storage. | Pending | — | Finish the current atomic write. Preserve committed chunks, stop before the next article and skip EMBED. |
| 9.4F.1 | Cancellation during embedding. Start at `_process_article_phase()` with EMBED_ONLY compatibility reporting, then follow `embed_articles()` through selection, concurrent requests, storage and activation. | Pending | — | Check between local reporting batches and before dispatching new work. Account for already submitted requests, retain committed vectors and stop before another window or a new activation. |
| 9.4F.2 | Verify cancellation end to end before resuming other work. Start at `request_article_cancellation()`, follow the active phase through `check_cancellation()` to `cancel_ingestion_job()`. | Pending | — | Cover queued, running, repeated and late requests across all five modes. Verify the first request time, matching terminal timestamps, preserved work, no false item failures and no restart. Distinguish task interruption from operator cancellation. |
| 9.4G.1 | Interrupted inventory safety. Start at `synchronize_articles()` and follow page validation, reconciliation and fresh replacement. | Pending | — | Reject empty, duplicate and inconsistent coverage. Interrupt after page one. Preserve original titles and actions, skip deletion and indexing, and verify replacement starts at page one. |
| 9.4G.2 | Processing integrity. Follow `execute_ingestion()` through preparation, chunk storage, vector writes, activation and outcomes. | Pending | — | Verify locked job identity, resource and phase before writes. Reject stale results. Preserve model pinning, completed coverage and reusable milestones. Isolate item errors, fail systemic errors once and publish only complete generations. |
| 9.4G.3 | Worker handoff. Start at `handle_delivery()`, replace the optional handler with shared execution and adapt delivery checks. | Pending | — | Compare inline and claimed execution for all modes. One job, saved mode, identical phase order and no duplicate transitions. EMBED_ONLY stays local. Redelivery after interruption cannot resume the job. |
| 9.4G.4 | Worker integration. Follow the HTTP trigger through Redis to the opt-in worker in disposable Compose. | Pending | — | Verify real delivery, duplicates, cancellation, failure, cleanup and shutdown during work. Confirm termination before handling an abandoned job. Keep the profile until verified. |
| 9.4H | Default startup and checkpoint review. Remove the temporary profile after 9.4G.4 passes. Update Compose checks, maps and operating notes. | Pending | — | Verify both environments. Resolve the open recovery-test finding, rerun affected checks and review the complete checkpoint before 9.8. |

## Approved decisions · 2026-12-21

All five decision batches are consolidated in the [specification](../spec.md#manual-article-job-recovery), [ERD](../erd.dbml) and [checkpoint plan](checkpoints.md). These are planned changes. Keep the implementation simple and run focused checks only. The owner runs full regression suites.

## Batch review log

Update the checkpoint and batch tables after each review. Append the date, checkpoint, batch, reviewed changes, checks and next action after each review. Track unresolved findings in the shared issues file and lasting decisions in project progress.

- 2026-12-20 · 9.1A · Shared non-GET authorization and API environment wiring. Reviewed the function-based middleware, settings and Compose wiring. Updated the health regression. Three runtime tests passed and two failed because the wrapper omitted await. All five passed with the proposed correction in memory.
- 2026-12-20 · 9.1B · Verified the saved await in src/main.py. All 5 runtime tests passed. The core suite passed 15 tests and 19 subtests including the disposable Compose stack. Code map and ingestion map checks passed. Closed the middleware issue.
- 2026-12-20 · 9.1C · Reviewed src/ingestion/routes/articles.py and application registration. Core suite passed 15 tests and 19 subtests including Compose. Both environments rejected missing, wrong and duplicate headers with 403. Authorized POST reached 503 only with a trailing slash. Logged the 307 redirect for correction.
- 2026-12-20 · 9.1D · Verified the redirect fix in both environments, all five explicit modes, invalid inputs and positive job IDs. Core suite passed 15 tests and 19 subtests including Compose. Omitted body and {} returned 422 and the OpenAPI 202 schema was empty. Resolved in the 9.1D correction below.
- 2026-12-20 · 9.1D correction · Confirmed explicit mode is intentional. Verified 422 for omitted or invalid input, 503 for all five explicit modes until dispatch, and the ArticleIngestionAccepted schema in both environments. All five runtime tests passed.
- 2026-12-20 · 9.2A · Verified the locked admission guard rejects queued and running article jobs. Added three queued-resource cases and replaced obsolete error-text checks with ArticleIngestionBusyError assertions. All 44 job and runtime tests passed on rerun with disposable Compose PostgreSQL. Both maps verified.
- 2026-12-20 · 9.2B · Verified queued and inline creation for all five modes from fresh PostgreSQL sessions. Queued jobs retain zero attempts and no start time. Inline jobs start attempt one. All 70 ingestion storage and app runtime tests passed. Codebase and ingestion maps verified.
- 2026-12-20 · 9.2C · Verified direct import from src/ingestion/services/dispatch.py. A separate session observed the committed job before simulated publication. Verified 202, 403, 409, 422 and sanitized 503 with the saved ID. All 72 storage and runtime tests passed. The temporary dispatcher fails after commit and leaves the job queued. Use disposable databases until publication and recovery are ready.
- 2026-12-20 · 9.2D · Verified Dramatiq 2.2.1 and redis 8.2.1, cached pool reuse, internal Compose address, timeouts, zero command retries and synthetic Redis enqueue, consume and acknowledgement. Core, ingestion storage and article mode integration suites passed 85 tests and 19 subtests. Both maps verified.
- 2026-12-20 · 9.2E · Renamed the shared broker factory to `get_ingestion_broker()`. All resources share the `ingestion` queue. Verified the direct HTTP publisher against disposable PostgreSQL and Redis with the test broker pointed at the isolated port. Five focused cases passed, including confirmed delivery, failure before enqueue and a simulated timeout after enqueue. Verified only the saved ID crossed the broker boundary, zero worker attempts and 409 on a second request. No full suite or API rebuild.
- 2026-12-20 · 9.2F.1 · Six focused cases passed in 1.03 seconds with mocked admission and broker calls. Verified three access denials, timeout, Redis and Dramatiq errors, sanitized HTTP 503 outcomes, the saved ID and a single publication attempt. No Docker or full suite.
- 2026-12-20 · 9.2F.2 · Initial automatic candidate lookup superseded by the manual recovery decision below.
- 2026-12-21 · 9.2F.2 · Start with `POST /ingestion/articles/jobs/{job_id}/recover` and a job-specific eligibility check. Review and connect reusable confirmation dialogs within each page checkpoint. Reviewed the superseded age-based query. Twelve focused checks passed using SQLite and the timezone guard. The query selected 41 with two candidates and the authorized recovery POST returned 404. Resolved by the subsequent verification below.
- 2026-12-21 · 9.2F.2 · Verified job-specific lookup and typed settings. Focused settings and dispatch checks passed 14 tests and 15 subtests. An in-memory SQLite route check verified the 17-second boundary, no fallback or publication, and rejection of unrelated jobs. Both Compose configurations passed through a timing override. Eligible requests still return 503 until locked recovery is implemented.
- 2026-12-21 · 9.2F.2 correction review · Nine focused timing and dispatch tests passed. In-memory SQLite route checks confirmed 403 before authorization, 422 for body or query input, 409 for ineligible IDs despite another eligible job, and the temporary 503 at exactly 60 seconds without publishing. Verified both maps and the Alembic head `5185606d4d6d`.
- 2026-12-21 · 9.2F.3A · Verified ed15d937a583 on disposable Compose PostgreSQL. All four prior statuses and an item survived upgrade and downgrade. Verified seven field types, defaults and nullability, CANCELLED persistence, eight independent downgrade guards, re-upgrade and alembic check. Removed the test volume. Development database unchanged.
- 2026-12-21 · 9.2F.3B · 21 focused tests passed in 11.95 seconds. Verified all five queued and inline modes, first-attempt reservation, HTTP error classification and immutable results for current and superseded attempts on disposable PostgreSQL. Logged the premature success diagnostic.
- 2026-12-21 · 9.2F.4A · Verified the shared publisher and post-commit diagnostic. 12 focused tests passed in 0.95 seconds. Simulated SQLAlchemy and network failures on transaction exit preserved the original ID and HTTP outcome, emitted no false commit success and never published twice. No Docker or full suite.
- 2026-12-21 · 9.2F.4B · Reviewed row locking, timing comments and reservation counters. Focused PostgreSQL tests passed 10 of 12 cases in 11.87 seconds, including concurrent requests, grace and cooldown boundaries and resource isolation. Either cancellation timestamp alone incorrectly reserved attempt 2. Correct and rerun before 9.2F.4C.
- 2026-12-21 · 9.2F.4B correction · All 12 focused PostgreSQL reservation cases passed in 11.77 seconds. Either cancellation timestamp now rejects recovery without modifying the row. Verified concurrency, grace and cooldown boundaries, resource isolation and state preservation. Cleared the open issue.
- 2026-12-21 · 9.2F.4C · Replace the preliminary lookup with locked reservation and pass its committed attempt number to the shared publisher. Awaiting manual application.
- 2026-12-21 · 9.2F.4C review · Four focused HTTP cases passed in 11.71 seconds against disposable PostgreSQL with simulated publication. Verified request guards, exact grace boundary, one reservation and publish across concurrent requests, lock release before publication, all three outcomes, cooldown and unchanged execution history. Removed the obsolete lookup from both maps.
- 2026-12-21 · Plan revision after 9.2F.4C · The earlier 9.2F.5A proposal was not applied. Insert 9.2F.4D–G first. Historical header checks describe the original implementation only. See [administrator sessions](../spec.md#administrator-sessions-and-public-access).

- 2026-12-21 · 9.2F.5A review · Applied before the planned session migration. The cancellation POST locks the article job, finalizes queued work immediately and preserves the first request time for running work. After starting Docker Desktop, five focused HTTP cases passed in 11.17 seconds against disposable PostgreSQL. Verified authorization, input rejection, missing and foreign IDs, terminal history, repeated requests and committed fields. Updated both maps. Worker execution and session enforcement were outside this review.

- 2026-12-21 · 9.2F.4D · Reviewed the public GET preview, shared emerald layout, role-based template directories and Jinja formatting setup. The static error is illustrative. No form submission or session cookie. Use local compiled assets before accepting credentials.

- 2026-12-21 · 9.2F.4E · Direct edits by request. Header dependency returns 401 for denied credentials and 503 when unconfigured. Added local CSS, Argon2id, login CSRF, safe redirects and cookies after successful storage. Focused checks passed including ten disposable PostgreSQL cases. Live sessions and dashboard destinations remain pending.

- 2026-12-21 · 9.2F.4E review · 32 focused login, runtime, settings and dispatch tests plus 15 subtests passed in 3.40s. Ten enqueue, recovery and cancellation cases passed against disposable PostgreSQL in 11.78s. The compiled stylesheet matched a fresh build. Verified 63 source map entries and regenerated and checked the ingestion map. Login success, throttling and storage failure used a stand-in. Lifespan supplies no login backend, so GET and POST /login return 503. Redis verification remains open. The management dependency accepts only the configured header at this point.

- 2026-12-21 · 9.2F.4E completion · The API lifespan owns a lazy Redis pool. Five validated submissions per client address in 60 seconds bound Argon2 work. Disposable Compose Redis verified fresh IDs, fixed TTL and expiry, throttle reset, 503 on outage, and independent health and header checks. One integration test plus 32 focused tests and 15 subtests passed. Dashboard routes remain planned.

- 2026-12-21 · 9.2F.4E follow-up · Both handlers use LoginBackendDep with the lifespan pool. Verify a supplied Origin against APP_PUBLIC_ORIGIN independently of Host and retain CSRF. Argon2 runs through asyncio.to_thread. Configured four attempts per 23 seconds in disposable Redis to verify overrides. Focused login, runtime, settings, dispatch and Compose checks passed (34 tests and 17 subtests).

- 2026-12-21 · 9.2F.4E final review · 33 focused tests and 15 subtests passed in 12.21s across authentication, runtime, settings and dispatch. Disposable Compose Redis confirmed distinct session IDs, expiry, throttle overrides and reset, and login failure during outage while health and header access remained available. Checked 67 code map entries and regenerated and verified the ingestion map. The login backend issue is closed. Next checkpoint is 9.2F.4F, still pending.

- 2026-12-21 · 9.2F.4F · Reused the existing fixed-TTL Redis keys. Session-bound CSRF headers keep path-only actions unchanged. Verified cookie cancellation, denied CSRF before cancellation, independent header fallback during session outages, and real Redis revocation and replay rejection. Exercised page and HTMX redirects on a test route only. Dashboard wiring awaits 9.8–9.9. Updated both maps and client instructions. The broader 4G verification remains pending.

- 2026-12-22 · 9.2F.4F final review · 39 focused tests passed in 23.43s across authentication, application runtime, dispatch and the PostgreSQL enqueue, recovery and cancellation routes. Disposable Redis confirmed logout revoked only the current session and rejected reuse. Cookie cancellation used a mocked service. Dashboard redirects used a test route. Validated 67 map entries and regenerated and checked the ingestion map. No blocking findings. 9.2F.4G remains pending.

- 2026-12-22 · 9.2F.4G · Checked independent header and cookie access for enqueue, recovery and cancellation in development and production settings. Mocked job and broker calls confirmed denials stop before work. Redis verified credential rotation, expiry and revocation. Existing PostgreSQL route checks passed. Public GET/POST and dashboard checks use test routes until actual pages, retrieval and MCP are wired. No application changes.

- 2026-12-22 · 9.2F.4G final review · Reran 45 focused tests in 22.56s. All passed. Disposable Redis rejected the original cookie after an administrator email change while its key still existed, and again after expiry. The management tests used mocked job and publication calls in both environments. Separate PostgreSQL route tests passed. Validated 68 code map entries and regenerated and checked the ingestion map. No blocking findings. 9.2F.5B remains pending.

- 2026-12-22 · After 9.2F.4G, added the requested cookie-only jobs placeholder so login has a working destination. The shared RTL dashboard shell uses local HTMX for logout. Verified login, mobile and desktop layout, logout and denied re-entry in Chrome against development Compose. 9.8 still owns the real list and PostgreSQL reads. 9.2F.5B remains pending.

- 2026-12-22 · Step 9 frontend maintenance · Separated assets/css/app.css from browser-ready src/static/{css,js,fonts}/. Updated build commands, static routing, template URLs and WOFF2 handling. The combined npm build and 22 focused checks passed. All six live files matched the build. No checkpoint advancement.

- 2026-12-22 · Off-plan review after 4G · 23 focused authentication and runtime tests passed in 11.97s including disposable Redis. Dashboard checks now use the real cookie-only jobs route. Reviewed sanitized authentication diagnostics. All six local assets matched an isolated npm build. Verified 70 code map entries. The placeholder performs no job reads. Failed-job replacement remains next.

- 2026-12-22 · 9.2F.5B · 52 focused tests passed in 23.58s. Disposable PostgreSQL verified immutable failed jobs and items, invalid targets, input rejection, exclusive replacement admission and commit before simulated publication. Confirmed, rejected and uncertain deliveries reported the new ID. Header and session access checks covered both environments. No migration. 9.3 remains pending.

- 2026-12-22 · Before 9.3 · Removed the unused execution retry delay from settings, Compose and the environment example. Replacement fixtures now start with a single failed execution. Eleven focused tests and two subtests passed in 30.83s covering timing, Compose, recovery and replacement. The future actor must disable automatic execution retries. Worker behavior remains unverified until implementation.

- 2026-12-22 · Pre-9.3 decision · Removed 9.6 and 9.7, the proposed lease table and unused timing settings. Atomic claim is planned for 9.3, transactional write checks for 9.4 and confirmed-stop manual repair for 9.12. Seven settings and Compose configuration tests plus 17 subtests passed. Worker behavior remains unimplemented.

- 2026-12-22 · Steps 9–10 · Use existing PostgreSQL records exclusively for detailed progress and failures. No schema additions, worker activity stream or separate advanced monitoring phase. Share execution in 9.4, reuse management dialogs, poll with HTMX and limit 9.12 to abandoned-job repair. Scheduling stays in Steps 27–28.

- 2026-12-22 · Step 9 · Share worker infrastructure for future resources and use standard shutdown. Consolidate dashboard work into 9.8 and 9.9 to finish each page after static review. Poll only active details. Keep repair in both clients at 9.12.

- 2026-12-22 · Decision 2C · Share worker infrastructure in 9.3 and phase coordination in 9.4. Keep the tested article handlers intact where possible. Tags and verse explanations also use HTML, so extract common processing helpers when a second resource establishes the required inputs. This keeps Step 9 article-only.
