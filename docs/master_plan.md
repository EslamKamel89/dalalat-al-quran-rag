# Articles RAG Master Plan

Deliver article context retrieval from IOQS ingestion through a tested FastAPI endpoint and a stateless MCP tool callable from ChatGPT. Add scheduled ingestion after the MCP milestone. [The project specification](spec.md) governs behavior. Use the [IOQS API observations](data_api_ssot.md) for endpoint samples and pagination details. Tags and verse explanations stay outside this plan. ChatGPT owns the conversation and answer generation. Application-managed answering, Rules retrieval, canonical verse lookup, and conversation persistence are outside this article-context milestone.

## How to work through the plan

- Follow the numbered steps in order. Each odd-numbered implementation has a paired even-numbered test step. Steps 15B and 16B add operational checkpoints. Guide each in small batches with exact commands, expected results and verification. Wait for the user’s redacted results and review changes before continuing.
- **Implementation steps.** Recheck the repository and any relevant `CODEBASE_MAP.json` entries. Generate the implementation code in the chat, starting at the feature entry point, with each target path and its exact contents or edits. Do not write implementation code into the repository. The user applies one batch at a time.
- **Before the first batch**, inspect staged and unstaged changes and relevant untracked files. Use this starting state to distinguish existing work from changes made during the step.
- **For each batch**, give only the next focused piece of the walkthrough, such as the entry point sketch, one TODO, or part of a larger branch. Identify what remains intentionally unfinished. Stop and wait for the user to say they applied the batch.
- **After each application**, compare the current files with the previous review, including staged, unstaged and untracked changes. Check affected callers and briefly report findings. Carry the user's actual names, signatures, behavior and design choices into the remaining work. If an issue blocks progress, give a correction as the next batch and repeat the review.
- **After the final batch**, review the applied diff and check the complete implementation against the step requirements before starting the paired testing step.
- **Testing steps.** Add test code and test-only fixtures directly to the project. Run the new checks and relevant existing tests. Report what passed, failed, or could not be verified. If an application change is needed, provide the fix in chat for the user to apply, then rerun the tests before continuing.
- Use Python's built-in `venv` for local Python tools and tests and Docker Compose for integration checks against real services. Use deterministic substitutes for IOQS and OpenAI embeddings in repeatable tests. Run external smoke checks separately when the required credentials or access are available.
- Reuse existing modules where appropriate and keep feature-specific code together under `src/`. Steps 1–6 retain their original handoff order for historical reference.
- For each manual implementation from Step 7 onward, show the entry point first. Explain what calls it and give a short example. Sketch its control flow with a few numbered `TODO` comments in execution order.
- Replace the first `TODO` with its code. When it calls a new helper, show that helper next and follow its calls down to the smallest operations before returning to the next `TODO`. Introduce imports, settings, models and dependencies where first needed. Give the exact file path and replacement location for each edit.
- Finish by showing the completed entry point with all temporary TODOs resolved. Flag any prerequisites that must be in place before running the feature.
- Follow the repository map workflow from the spec. If a map exists and a manual change affects it, include the proposed map edit in the handoff and verify it during the test step. Initialize the map only if requested.

## Phase 1 — Runtime and article storage

### 1. Implement the project runtime

**Code handoff order:** dependency declarations and environment template → shared settings and existing diagnostic integration → FastAPI application entry point and health route → container build and Docker Compose configuration.

Start a minimal application with the PostgreSQL/pgvector and Redis services. Separate development and production settings. Keep API keys and connection secrets outside committed configuration. Set up local development with `python -m venv .venv`. Keep the health route independent of RAG business logic.

### 2. Test the project runtime

Add startup, health route, and settings tests. Verify the local environment can import the app, Docker Compose configuration resolves in both environments, and the app and dependencies start in a disposable Compose environment. Confirm developer diagnostics are silent by default.

### 3. Implement async persistence and the article schema

**Code handoff order:** async database settings and session lifecycle → article model with original and cleaned HTML → chunk and generation models → embedding model registry and vector models → Alembic configuration and revisions → repositories and registry configuration.

Use PostgreSQL with the `vector` extension and async SQLModel sessions. Implement the article, generation, chunk, registry, and embedding schema defined in [erd.dbml](erd.dbml). Use its variable-length `vector` column with per-configuration dimension validation. Verify the search approach for OpenAI `text-embedding-3-large` at 3,072 dimensions on the deployed pgvector version.

### 4. Test migrations and storage

Add PostgreSQL integration tests for migrations on a fresh database, async sessions, vector insert and search at 3,072 dimensions, and registry and source uniqueness. Verify a chunk can have vectors of different dimensions from two model configurations and that a query selects only the intended configuration. Check original and cleaned HTML storage, chunk generation, and historical metadata relationships.

## Phase 2 — IOQS article ingestion

### 5. Implement the IOQS client, article mirroring and durable scan history

**Code handoff order:** upstream schemas, settings, client and lifecycle classification → job and item models → async Alembic autogeneration and revision review → repositories → transactional mirroring, report reconstruction and automatic deletion.

Build the HTTPS requests using `{limit}/{page}` in the path. Validate pages and track full inventory coverage. Mirror upstream records, stamp `last_ingestion_time` on local writes, and apply the specified comparison with upstream `updated_at`. Apply explicit soft deletes and automatically hard-delete missing articles at the end of a validated full scan. Reject stale writes. When a fresh scan returns the same soft-deleted ID with explicit `deleted_at: null`, restore the existing row and mark it pending regardless of the routine timestamp cutoff. Ignore `enabled` for eligibility.

Create a unique job per scan. Keep `source_type` on both jobs and items. Store historical `source_id` and key each item by `(job_id, source_type, upstream_id)`. Scope article reporting and deletion checks to article items. Persist job transitions, timestamps, coverage and the next page. Commit mirror writes, article snapshots and checkpoints together. Preserve previous pages on failure. Store independent failure flags and prevent duplicate entries on replay. Persist missing snapshots only after full validation. Recheck local snapshots under lock and commit deletions, derived content cleanup, missing records and job completion atomically. Rebuild reports from job history after restarts, edits and article deletion. Return immutable article items with local ID, upstream ID, observed title, and lifecycle action. Derive totals and provide `by_action()` groups. Include local snapshot titles for missing articles and retain page count and inventory completeness.

### 6. Test the IOQS client, mirroring and durable history

Add HTTP fixture and database tests for paginated responses, repeated or mismatched pages, inserts, qualifying updates, unchanged records, precise timestamps, and restart-safe repeated writes. Cover soft deletion followed by automatic restoration with unchanged or null `updated_at`, repeated live observations, stale updates, partial scans, and automatic hard deletion after a validated nonempty inventory. Verify that a zero-total response fails the job without deleting articles or derived content, and that a subsequent nonempty scan succeeds. Document the accepted timestamp cutoff behavior with a test. If upstream access is available, smoke test one small live page separately.

Use storage fixtures to verify that the same upstream ID can occur under distinct resource types in one job, that duplicate triples fail and that article reports and deletion checks exclude other types. Test migrations, job creation and transitions, atomic page checkpoints and rollback, failure after committed pages, independent failure flags, duplicate execution, reconstruction in fresh sessions, historical titles after updates and deletion, and rollback of all deletions on a snapshot conflict. Verify generated local IDs, immutable tuples, title snapshots for stale and missing articles, all six groups, empty groups, derived counts, and rollback behavior. A partial inventory must never delete absent articles or publish missing records.

### 7. Implement cleaning, chunking, and indexing

**Manual walkthrough** — Article indexing service → load and validate the article → clean HTML and classify content → extract passages and split chunks using tokenizer utilities → embed batches through the OpenAI adapter → validate and publish chunks and generations. Follow placeholder and failure paths where they branch.

Store the full sanitized HTML in `articles.cleaned_html` and preserve readable Arabic passage text and locations. Keep placeholders in the mirror without embeddings. Enforce token limits including prefixes. Use bounded embedding batches. On restoration, rebuild sanitized HTML, chunks, and embeddings from the current indexable content. On each qualifying rebuild, persist pending indexing state with the mirror write, clear the old cleaned HTML, remove old chunks before generating replacements, and publish only complete compatible results. Gate writes on current source identity, version, and lifecycle. Keep failed and pending builds retryable independently of the timestamp cutoff.

### 8. Test cleaning, chunking, and indexing

Add fixture-based tests for RTL HTML, unsafe markup, placeholders, long passages, token limits, section boundaries, and embedding batching and dimension failures. Verify that restored articles become searchable only through a fresh complete generation and that pre-deletion work cannot be published. Verify replacement order, generation completeness, stale result rejection, safe retry after partial failure, visibility during rebuild, and retained citation metadata.

## Phase 3 — Background processing and operations

### 9. Implement background execution, recovery and the local trigger

**Manual walkthrough** — Development-only enqueue route → Redis/Dramatiq enqueueing and worker entry point → scan orchestration and recovery → lease operations using Step 5 jobs and items → lease model and migration. Include Compose wiring for the worker.

Reuse Step 5 history and resume interrupted scans from durable page checkpoints, retaining original actions and validating inventory coverage across retries. Use leases, bounded retries, idempotent processing, and terminal failure reporting. Keep the HTTP trigger local-only and enqueue through the same service that scheduled jobs will use. Ensure the local route returns without waiting for IOQS or embedding requests.

### 10. Test workers, recovery, and the local trigger

Add tests for enqueue behavior, job status and counters, duplicate delivery, overlapping scans, expired leases, durable resume, and retry after the mirror write. Verify failed builds are picked up independently of article timestamps and that production does not expose the manual route. Run a worker integration check using PostgreSQL and Redis.

Interrupt a worker after page commit and verify recovery resumes the same job without duplicate items or rewritten actions. Test lease loss, stale worker rejection, retry resolution and resumed coverage validation.

## Phase 4 — Article context retrieval and FastAPI

### 11. Implement the stateless article retrieval service

**Manual walkthrough** — Retrieval service → request validation and retrieval settings → model-aware article queries → deterministic ranking and filtering → result schema and citation metadata assembly.

Accept the search query on each request. Search compatible vectors from complete generations of live articles. Bound candidate search and returned chunks, apply relevance and deduplication, and return the ranked list. Include chunk text and ID, local and IOQS article IDs, title, absolute article and chunk URLs, generation ID, chunk position or section, embedding configuration, and retrieval configuration version. Include rank and retrieval score for debugging and identify the score metric or ordering convention. Keep each request independent of prior requests.

### 12. Test article retrieval and traceability

Add tests for Arabic queries, deterministic ranking, compatible vectors, deleted and incomplete source exclusion, bounded results, deduplication, empty results, and metadata accuracy. Verify a returned chunk can be traced back to its article, generation, and embedding configuration. Run search against a PostgreSQL fixture corpus.

### 13. Implement FastAPI retrieval, article citations and ingestion reports

**Manual walkthrough** — FastAPI router registration → each retrieval, article, chunk and ingestion report handler in turn → its HTTP adapters and read services → applicable Jinja2 templates and HTMX, Tailwind CSS and Alpine.js assets.

Expose the context retrieval service for testing and serve the full sanitized article and a direct citation view for each chunk. Support RTL Arabic and direct links from ChatGPT, with clear status for removed or superseded passages. Keep the local endpoint for triggering ingestion separate.

Serve a per-job HTML ingestion report from the Step 5 persisted history, following [the report specification](spec.md#64-article-ingestion-reports). Include the summary, coverage, and all nine title and count sections.

### 14. Test the FastAPI endpoints

Add HTTP tests for results and metadata, input validation, empty results, and citation pages, including deleted sources and sanitized HTML. Run an integration check from the manual scan trigger through retrieval, then follow both returned URLs and verify the full article and the exact cited chunk. Check RTL rendering and unavailable historical chunks.

Test report lookup by job, missing jobs, all nine sections, derived totals, empty and partial scans, escaped Arabic titles, and historical rendering after source changes or deletion.

## Phase 5 — MCP context tool and ChatGPT

### 15. Implement the MCP context tool

**Manual walkthrough** — FastAPI mount and lifecycle → MCP server and connection access configuration → feature tool registration and handler → tool input and output adapters. Include deployment configuration.

Expose one article context tool to ChatGPT. Accept a query and return the same ranked chunk list and metadata as FastAPI. Tool access and caller authentication follow the chosen connection setup. The tool stores no chat state and performs no answer generation. Keep ingestion operations outside its tool surface.

### 15B. Prepare local team testing through Cloudflare Tunnel

Start the local Compose stack and use the local trigger to index real IOQS articles. Verify retrieval locally. Configure a named Cloudflare Tunnel on a stable development hostname and route only MCP and the required citation paths to the local application. Deny other paths, including ingestion and reports. Configure team access and verify the public HTTPS links, access restrictions and tunnel shutdown procedure. Keep the host awake during testing.

### 16. Test MCP and verify ChatGPT integration

Use the Step 15B endpoint for team testing in ChatGPT. Record team feedback and any access limitations.

Add tests for discovery, tool invocation, input validation, error handling, and payload parity with FastAPI. Use a real MCP client to retrieve context for an Arabic query and verify the provenance and both absolute citation links. When ChatGPT access is available, verify that ChatGPT can call the tool and use the returned passages to answer. Start evaluating retrieval quality once the tool is usable. Record representative Arabic queries, expected supporting passages, and misses so quality testing can continue while scheduled ingestion is built.

### 16B. Deploy to EC2 and transfer PostgreSQL

After Step 16, write and follow a step-by-step guide in `docs/deployment.md`. Record the verified commands without credentials.

1. Size and provision a single Ubuntu EC2 instance with persistent storage. Restrict SSH to administrators, install Docker Compose and pull the tested GitHub revision using a read-only deploy key.
2. Inject production variables at Compose invocation from securely loaded shell values. Configure the production HTTPS base URL and Cloudflare proxy per [the deployment requirements](spec.md#deployment-and-data-transfer). Check origin reachability and host filtering. The current loopback-only API binding needs an explicit ingress path.
3. Start only PostgreSQL and a fresh Redis service. Match the local PostgreSQL 17 and pgvector versions. Prepare an empty target database and verify its identity before restoring.
4. Pause local ingestion, drain workers and confirm no active jobs remain. Verify the source contains only intended data. If fixtures are mixed in, prepare a clean copy and validate it first. Record source counts, Alembic revision, embedding configuration and a sample Arabic retrieval result.
5. Export a custom-format `pg_dump` excluding lease rows. Transfer it over SCP, compare checksums and run `pg_restore` with error stopping and production ownership. Restore the schema before applying any outstanding Alembic migrations. Keep the source intact and retry failed restores in a fresh empty target.
6. Compare counts, revision, vector dimensions, generation completeness and sample retrieval with the source at the same revision. Start the production API and worker, then verify health, MCP discovery and invocation, production citation URLs and denial of development routes. Confirm no re-embedding was needed.
7. Secure or remove temporary archives after verification. Document backups, restore rehearsal, rollback and routine releases using Git, Alembic and Compose. Preserve the production volume. Record cutover results before Step 17.

## Phase 6 — Post-MCP scheduled ingestion

### 17. Implement the production scan schedule

**Manual walkthrough** — Scheduler entry point → startup lifecycle and APScheduler registration → schedule settings and scan callback. Include production Compose wiring.

Configure a single scheduling owner with an explicit timezone and interval. Use the existing enqueue operation, with database leases handling overlap and recovery.

### 18. Test scheduling

Add scheduler tests for registration, configured interval and timezone, startup behavior, and the shared enqueue path. Run a Compose smoke check that shows one schedule owner and one successful fixture-backed job through the worker.

## Phase 7 — Later retrieval quality improvements

### 19. Implement the selected retrieval improvement

**Manual walkthrough** — Existing retrieval service at the point where ranking changes → candidate selection or reranking component → evaluation-approved settings and diagnostic metadata.

Use the Arabic query set and baseline results collected during MCP testing. Select reranking or another technique based on observed retrieval misses. Keep article and chunk links stable and preserve the trace metadata as candidates are reordered or filtered.

### 20. Test the retrieval improvement

Add regression and evaluation tests. Compare the baseline and candidate on the same Arabic queries for relevance, latency, and resource cost. Check citation and metadata parity across FastAPI and MCP. Report trade-offs before making the improvement the default.

## Later resource milestones

When work begins on tags or verse explanations, follow the [shared scanning plan](spec.md#shared-scanning-for-later-resources). First verify the new API, then extract the common workflow from the article scanner and run the article regression suite before adding the new handler. Repeat the comparison for the third resource. This work is outside the current article milestone.

## Completion criteria

The MCP milestone is complete when the manual endpoint can trigger ingestion, FastAPI exposes the article context for testing, and ChatGPT can retrieve traceable chunks through the MCP tool. Verify scheduled ingestion separately after that milestone using the same ingestion service. Record test results and any external access blocker.
