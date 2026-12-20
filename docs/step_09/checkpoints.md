# Step 9 checkpoint plan

Implement background article ingestion in the [approved walkthrough order](../master_plan.md#9-implement-background-execution-recovery-and-the-manual-trigger). Track status and evidence in [Step 9 progress](progress.md). See the [recovery contract](../spec.md#61-scheduling-jobs-and-recovery), [article scan rules](../spec.md#62-first-release-article-scan) and [lease schema](../erd.dbml).

Step 8 verified the inline pipeline. [run_ingestion()](../../src/ingestion/services/ingestion.py) creates a job and coordinates four passes. [synchronize_articles()](../../src/articles/services/mirroring.py) currently rejects a partially committed scan. Extend these paths so one article job survives delivery retries and worker restarts.

## 9.1 Protected FastAPI entry point

- Start at route registration. Register the protected POST enqueue route in development and production. Require encrypted transport through to the production origin.
- Require every non-GET application request, including HEAD and OPTIONS, to supply an Authorization header matching the entire secret value configured in .env. Reject missing, invalid or ambiguous credentials before side effects and fail closed when unconfigured. Keep secrets out of public pages, scripts, URLs and logs. Preserve existing GET access rules outside worker monitoring. Use a shared request guard, a placeholder in the example environment file and a constant-time comparison. Document the proposed setting `APP_AUTHORIZATION_SECRET`. Use the literal value without adding a Bearer prefix.
- Validate the mode before creating work. Return an acceptance response with a durable job ID without waiting for ingestion. Define how the caller sees an overlapping request or failed enqueue.
- Trace a request with numbered TODOs through job admission, dispatch and response. Follow each dependency in order.

| Requested mode | Passes in order |
| --- | --- |
| `full` (default) | Synchronize → prepare → chunk → embed |
| `sync_only` | Synchronize |
| `prepare_only` | Synchronize → prepare |
| `chunk_only` | Synchronize → prepare → chunk |
| `embed_only` | Embed compatible local chunks |

**Review** — In both environments a valid secret allows enqueueing. Missing, wrong or unconfigured credentials create no job or message. An omitted mode selects full. An invalid mode creates no job or message. The request never performs IOQS or embedding work.

## 9.2 Durable admission and Redis dispatch

- Reuse job admission to persist the article identity, mode, initial phase and scan settings before dispatch. Keep overlapping requests from starting parallel scans.
- Enqueue the committed job ID through Dramatiq. Define recovery for a crash between commit and publish, an ambiguous publish result and Redis unavailability. Keep PostgreSQL authoritative.
- Configure broker durability, acknowledgements and redelivery. Bound retries and backoff across redeliveries.

**Review** — Trace both a lost message and a duplicate message for job 42. Recovery can find the original job without creating another history.

## 9.3 Article worker entry point and Compose

- Register only the article actor. Load the job and reject another resource before any mutation. Ignore terminal deliveries. Keep worker lifecycle and generic orchestration separate from article operations.
- Wire Redis and the worker into Docker Compose. Scope async resources to their execution lifetime and close them on cancellation and failure. Use safe diagnostics keyed by job ID.
- Sketch ownership acquisition, execution, retry and release in call order. Follow those calls through 9.4–9.7.

**Review** — Identify the producer and consumer of the same queue, the worker startup command and the path that prevents a foreign job from touching any lease.

## 9.4 Resume the coordinator

- Extend `run_ingestion()` to run an admitted job under its resource lease. Preserve the existing inline contract. Read the saved mode, current phase and pinned model ID on recovery.
- Resume only requested passes. Advance after bounded work is durably accounted for. Resume unfinished articles from stored milestones, including unchanged articles and partial builds.
- Distinguish interruption and retryable errors from terminal failures. Persist attempts, resolve item failures on success and retain individual failures when other work completes. Record systemic failure or exhausted retries with a finish time.

**Review** — A full job interrupted in chunking resumes there. A separate embed-only job creates local items, leaves inventory incomplete and never contacts IOQS. Neither path repeats deletion.

## 9.5 Resume article synchronization

- Resume from the saved one-based next page and page size. Reconstruct committed identities from article items and validate coverage against the original total and scan bounds.
- Preserve atomic page commits, original actions and titles. Reject duplicate or inconsistent coverage and empty inventories. Allow missing-record deletion only after verified complete coverage.
- Keep synchronization failure from starting later passes. Preserve completed coverage when later processing fails.

**Review** — After page 1 commits, redelivery continues at page 2 with page 1 intact. After inventory completion, redelivery skips synchronization entirely.

## 9.6 Lease operations and stale worker protection

- Implement atomic acquisition, renewal, expired takeover and conditional release by resource. Validate job ownership and resource together. Use existing job attempts to distinguish successive workers for the same job where appropriate.
- Check current ownership inside transactions that commit pages, deletions, processing results, phase changes or failure state. Stop on lease loss. Prevent a stale worker from releasing its successor’s lease.

**Review** — Trace two deliveries of job 42 across expiry. Only the current attempt can write or release. Another resource remains untouched.

## 9.7 Lease model and migration

- Map `ingestion_leases` to the ERD with the existing source enum as primary key, owner job foreign key and timezone-aware expiry. Register metadata and provide a reversible Alembic migration.
- Review upgrade and downgrade scope against existing job history and shared types.

**Review** — The model and migration agree with the ERD. Downgrade preserves jobs, items and shared enums. Step 10 verifies the migration round trip and schema drift.

## 9.8 Static public job list

Deliver `src/ingestion/templates/jobs.html` in chat for manual copying and review. Use the shared wrapper, Tailwind and daisyUI with fictional static examples only. Include active work, recent jobs, mode, resource, status, phase, attempt, timestamps, elapsed time, failure counts and links to details. Show an empty queue example and distinguish an idle worker from unknown worker availability.

**Review** — Verify the copied layout before adding routes, live bindings, HTMX or Alpine.js. Keep the page read-only with no secret input or trigger controls.

## 9.9 Static public job detail

Deliver `src/ingestion/templates/job_detail.html` as a separate static checkpoint. Review the copied template before integration. Show job 42 running, then illustrate success, completion with item failures, retry, interrupted execution and terminal failure using clearly labeled examples.

- Summarize job ID, resource, mode, status, phase, model pin, queue wait, start, finish, elapsed time, attempts, lease expiry, heartbeat and data freshness.
- Show synchronize, prepare, chunk and embed separately. Include requested, skipped, failed and inapplicable states, supported totals, completed and remaining work, current operation and duration.
- Show committed pages, next page, page size, expected inventory, coverage, mirror actions, active record ID, batch position, passage, chunk and vector counts when available.
- Include a timestamped timeline of state changes, retries, recovery and final outcome. Separate job-wide failures from item failures. Show safe category, affected phase, public-safe identifier, last successful milestone, blocked work and retry outcome when known.

**Review** — A reader can tell what committed, what is happening now, what failed and what is unknown. No fabricated percentages or implied success from missing evidence.

## 9.10 Public GET routes and PostgreSQL reads

Wire the reviewed pages to `/diagnostics/ingestion/jobs`, `/diagnostics/ingestion/jobs/{job_id}` and the detail route’s `/progress` fragment. All three GETs are public. Keep the protected manual trigger separate. Use bounded queries and pagination for history and failures.

Read jobs, job items, leases and applicable processing records. Derive committed pages from `next_page - 1` for synchronized modes and count outcomes from that job’s items. Keep historical results independent of later mirror changes. Mark unsupported values unknown and embed-only inventory inapplicable. Add no monitoring tables.

**Review** — Inspect every public response including fragments. Allowlist fields and escape text. Exclude raw errors, stack traces, payloads, credentials, private content and internal infrastructure identifiers.

## 9.11 Live activity and refresh

- Emit only missing runtime detail at worker and orchestration boundaries. Capture worker readiness and heartbeat, transitions with previous and new state, stage start and finish, page fetch and commit, inventory finalization, cleaning, classification, extraction, chunking, embedding, validation, publication, retry, takeover and terminal events. Report commits only after success.
- Use expiring worker heartbeats and a bounded Redis event history keyed by resource, job and attempt. Include timestamps and safe counts. Ignore superseded attempts for live state. Keep reporting optional and independent of broker operations and processing helpers.
- Load immediately. Poll visible, focused pages every 30 seconds without overlapping requests. Pause when hidden or blurred and refresh on return. Stop detail polling after rendering the terminal result. Keep the list able to discover new jobs.

**Review** — PostgreSQL wins on terminal state. Missing or stale Redis data is labeled explicitly and cannot fail ingestion. Expired history is unavailable. A missed heartbeat alone never proves failure.

## 9.12 Complete the entry point and hand off

- Revisit the route and worker from request through terminal state. Resolve outstanding TODOs and document prerequisites, Compose startup, all five mode examples, status checks and recovery in [commands.md](../../commands.md).
- Review the final staged implementation, maps and [open issues](../current_step_issues.md). Record completion in [project progress](../progress.md) only after all blockers are resolved.
- Hand off to [Step 10](../master_plan.md#10-test-workers-recovery-and-the-manual-trigger) for deterministic interruption, retry, isolation, migration and PostgreSQL/Redis integration tests. Real IOQS synchronization starts in Step 11. Step 10 also checks authorization across methods, public rendering and redaction, polling, transitions, stale attempts and Redis outages. Steps 25–26 extend monitoring. Scheduling remains deferred.

## Manual batch workflow

Each checkpoint may need several focused batches. Before each batch, read open issues, review staged and unstaged changes and inspect new files. Review the ingestion map generator and template, regenerate the map and run its `--check` verification. Keep planned calls distinct from implemented ones. Validate affected code map entries. Stage reviewed changes with `git add -A` at the repository root and verify a clean working tree against the index.

Provide one batch in chat with exact locations and inline examples. Wait for manual application, review against the index and record findings before continuing. Handle corrections the same way. Leave commits to the user.

After each checkpoint, compare `git diff` with the previous index baseline, inspect untracked files and check `git diff --cached` for baseline changes. Summarize the actual implementation in the progress log and adapt the next checkpoint to the reviewed code. Then stage the reviewed changes with `git add -A`. Confirm `git diff --exit-code` succeeds and `git ls-files --others --exclude-standard` returns nothing. The resulting index is the baseline for the next checkpoint.
