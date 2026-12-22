# Articles RAG Master Plan

Deliver article context retrieval from IOQS ingestion through a tested FastAPI endpoint and a stateless MCP tool callable from ChatGPT. After production verification, deliver optional AI formatting and finally production scheduling. [The project specification](spec.md) governs behavior. Use the [IOQS API observations](data_api_ssot.md) for endpoint samples and pagination details. Tags and verse explanations stay outside this plan. ChatGPT owns the conversation and answer generation. Application-managed answering, Rules retrieval, canonical verse lookup, and conversation persistence are outside this article-context milestone.

## How to work through the plan

- Review [open issues](current_step_issues.md) before every step and checkpoint. Record each finding as it arises, including its impact and how to verify the fix. Remove the entry once the fix is verified. Open issues block step completion and entry into the next step, including paired testing. Unverified IOQS inventory authority alone is exempt for Step 7 and remains documented in the API observations. After completing each step, reset the file to its heading and instructions.

- Follow the numbered steps in order. Each odd-numbered implementation has a paired even-numbered test step. Steps 14B and 20B add operational checkpoints. Guide each in small batches with exact commands, expected results and verification. Wait for the user’s redacted results and review changes before continuing.
- **Implementation steps.** Recheck the repository and any relevant `CODEBASE_MAP.json` entries. Generate the implementation code in the chat, starting at the feature entry point, with each target path and its exact contents or edits. Do not write implementation code into the repository. The user applies one batch at a time.
- **Before the first batch**, inspect staged and unstaged changes and relevant untracked files. Use this starting state to distinguish existing work from changes made during the step.
- **For each batch**, give only the next focused piece of the walkthrough, such as the entry point sketch, one TODO, or part of a larger branch. Identify what remains intentionally unfinished. Stop and wait for the user to say they applied the batch.
- **After each application**, compare the current files with the previous review, including staged, unstaged and untracked changes. Check affected callers and briefly report findings. Carry the user's actual names, signatures, behavior and design choices into the remaining work. If an issue blocks progress, give a correction as the next batch and repeat the review.
- **After the final batch**, review the applied diff and check the complete implementation against the step requirements before starting the paired testing step.
- **Testing steps.** Add test code and test-only fixtures directly to the project. Run the new checks and relevant existing tests. Report what passed, failed, or could not be verified. If an application change is needed, provide the fix in chat for the user to apply, then rerun the tests before continuing.
- Use Python's built-in `venv` for local Python tools and tests and Docker Compose for integration checks against real services. Use deterministic substitutes for IOQS and OpenAI embeddings in repeatable tests. Run external smoke checks separately when the required credentials or access are available.
- Reuse existing modules where appropriate and keep feature-specific code together under `src/`. Steps 1–6 retain their original handoff order for historical reference.
- From Step 7 onward, apply the [resource reuse guidelines](spec.md#preparing-for-reuse-across-content-resources) in each manual batch and paired review. Identify which operations can work unchanged for tags and verse explanations. Keep article assumptions in the caller or a small resource-specific helper. Check that shared logic can be exercised independently of the article database and API.
- For every HTML page, follow the [static UI checkpoint and review](spec.md#html-pages-and-feature-ownership) first. Supply complete styled markup for the user to copy. Resume the usual entry-point walkthrough after reviewing the copied file. The user adds HTMX and Alpine.js within the same page checkpoint.
- Include explanatory comments directly in the code handed over at each checkpoint. Use realistic fictional values to follow data through a loop, branch or function call. Explain why the decision matters and show what changes. Label assumed measurements and check arithmetic, units and boundaries. Keep useful examples when resolving temporary TODOs.

  Example comment above the passage assembly loop in `_group_ranges()`:

  ```python
  # Example with limit=640 and illustrative counts including the title and section.
  # The first passage already fits (280 tokens), so start with group[1:].
  # Adding the second brings the input to 510 tokens. The third would make it 690.
  # Yield the first two passages, then try to fit overlap before the third.
  ```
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

Create a unique job per scan. Keep `source_type` on both jobs and items. Store historical `source_id` and key each item by `(job_id, source_type, upstream_id)`. Scope article reporting and deletion checks to article items. Persist job transitions, timestamps, coverage and the next page. Commit mirror writes, article snapshots and checkpoints together. Preserve previous pages on failure. Store independent failure flags and prevent duplicate entries on replay. Persist missing snapshots only after full validation. Recheck local snapshots under lock and commit deletions, derived content cleanup, missing records and inventory completion atomically. Rebuild reports from job history after restarts, edits and article deletion. Return immutable article items with local ID, upstream ID, observed title, and lifecycle action. Derive totals and provide `by_action()` groups. Include local snapshot titles for missing articles and retain page count and inventory completeness.

### 6. Test the IOQS client, mirroring and durable history

Add HTTP fixture and database tests for paginated responses, repeated or mismatched pages, inserts, qualifying updates, unchanged records, precise timestamps, and restart-safe repeated writes. Cover soft deletion followed by automatic restoration with unchanged or null `updated_at`, repeated live observations, stale updates, partial scans, and automatic hard deletion after a validated nonempty inventory. Verify that a zero-total response fails the job without deleting articles or derived content, and that a subsequent nonempty scan succeeds. Document the accepted timestamp cutoff behavior with a test. If upstream access is available, smoke test one small live page separately.

Use storage fixtures to verify that the same upstream ID can occur under distinct resource types in one job, that duplicate triples fail and that article reports and deletion checks exclude other types. Test migrations, job creation and transitions, atomic page checkpoints and rollback, failure after committed pages, independent failure flags, duplicate execution, reconstruction in fresh sessions, historical titles after updates and deletion, and rollback of all deletions on a snapshot conflict. Verify generated local IDs, immutable tuples, title snapshots for stale and missing articles, all six groups, empty groups, derived counts, and rollback behavior. A partial inventory must never delete absent articles or publish missing records.

### 7. Implement cleaning, chunking, and indexing

Introduce dependencies as each operation is reached. Start with `nh3` and BeautifulSoup using `lxml`. Then use `langchain-core` Documents for passages, `langchain-text-splitters` for chunking and `langchain-openai` for embeddings. Verify compatible versions and record pins at each checkpoint.

**Manual walkthrough** — Start at the [four-phase coordinator](spec.md#four-phase-article-ingestion). Finish synchronization, prepare all eligible articles, persist chunks across the inventory, then embed stored chunks. Reuse the existing cleaner, extractor and chunker.

Follow [registry selection and lifecycle](spec.md#43-database-driven-embedding-configuration). Pin the registry ID for chunking and embedding. Open a shared client only for embedding batches. Use Alembic for the unique nullable configuration key. Run the system seeder separately after migration to install the historical and prefixed configurations. Thread the selected encoding, limits and input format through chunking and validation. Store vectors under the resolved ID. Close resources on every exit.

Step 7 owns mode and phase routing and reviewed migrations for job progress, CLEANED and CHUNKED milestones, failure phase, local-only items and generation snapshot and model identity. Use the revised initial migrations for the disposable local database and create standalone scans as sync_only. Preserve the standalone scan interface. Step 9 wires workers and recovery.

Store the full sanitized HTML in `articles.cleaned_html` and preserve readable Arabic passage text and locations. Keep placeholders in the mirror without embeddings. Share deterministic `build_embedding_input()` with diagnostics and keep the result transient. Use the [640/64 defaults](chunking_experiment.md). Count prefixes toward the 640-token limit and target 64 tokens of overlap within each section. Use bounded embedding batches. On restoration, rebuild sanitized HTML, chunks, and embeddings from the current indexable content. On each qualifying rebuild, persist pending indexing state with the mirror write, clear the old cleaned HTML, remove old chunks before generating replacements, and publish only complete compatible results. Gate writes on current source identity, version, and lifecycle. Keep unfinished builds retryable independently of the timestamp cutoff.

### 8. Test cleaning, chunking, and indexing

Test schema-only upgrade, downgrade and re-upgrade before seeding. Verify explicit system seeding twice, collision rollback, preservation of legacy rows and vectors, and refusal to drop populated configuration keys. Scope existing seed assertions by configuration. Verify selector uniqueness, invalid configuration rejection, one configuration resolution per relevant job and no embedding client during local phases, cleanup on failure and cancellation, tokenizer isolation, model limits and incompatible vector rejection.

Verify classification from sanitized text nodes, preservation of Arabic text and citation metadata through Document splitting, and token budgets including prefixes. Test the 640/64 defaults, configurable overrides, reduced overlap when space is limited and zero overlap across sections. Mock the embedding adapter for deterministic checks.

Verify all five mode plans, phase barriers, credential-free local processing, invisible partial generations, cross-article vector mapping and compatible embed-only replay. Verify phase gating, job and identity matching, empty work, bounded batches, cursor progress after failure, unchanged retries and item-level failure reporting. Verify synchronization can leave a running job ready for indexing. Use the [observed IOQS HTML patterns](data_api_ssot.md#article-html-samples) to build deterministic fixtures for adjacent Arabic spans, lists, Word-style markup and articles without explicit headings. Add fixture-based tests for RTL HTML, unsafe markup, placeholders, long passages, token limits, section boundaries, and embedding batching and dimension failures. Verify that restored articles become searchable only through a fresh complete generation and that pre-deletion work cannot be published. Verify replacement order, generation completeness, stale result rejection, safe retry after partial failure, visibility during rebuild, and retained citation metadata.

## Phase 3 — Background processing and operations

### 9. Implement background execution, recovery and the manual trigger

**Rule 1 — Simplicity comes first.** Choose the smallest implementation that supports the normal workflow and protects access and committed data. Defer rare conflicts to manual repair. Avoid speculative infrastructure, schema changes and automation. Raise only blocking decisions or serious risks.

**Manual walkthrough** — Protected enqueue, Redis publication, worker entry point and Compose, atomic job claim, coordinator and transactional write checks, monitoring and manual repair.

Implement only the article task from the [three-task design](spec.md#61-scheduling-jobs-and-recovery). Bind its entry point to `article` and keep orchestration separate from article-specific operations.

Apply the same header-or-cookie checks to enqueue, recovery and cancellation when implementing [administrator sessions and public access](spec.md#administrator-sessions-and-public-access). Review the static login page first. Replace global method-based authorization with private router dependencies. Keep public RAG testing, retrieval and MCP independent of browser sessions.

Implement [manual recovery](spec.md#manual-article-job-recovery), [worker execution and cancellation](spec.md#worker-execution-and-cancellation) and the [private dashboard](spec.md#background-job-monitoring) in the [checkpoint order](step_09/checkpoints.md). Migrate dispatch and recovery metadata, cancellation timestamps and CANCELLED status. Keep one process and one thread. Share worker startup, actor registration, resource-scoped claims and cleanup across articles, future tags and verse explanations. Keep processing in resource-specific handlers. Enable only the article actor in Step 9. Claim each queued job once in 9.3. Use normal Dramatiq shutdown and a Compose stop grace period without custom signal handlers. After forced termination, confirm the worker has stopped before manual repair. Check cancellation at existing safe boundaries between pages, articles, batches and phases. Finish the current atomic operation first. Preserve committed results across abandonment. Review each static page before integration. Defer periodic recovery monitoring to Step 27.

Require an explicit manual mode from sync_only, prepare_only, chunk_only, embed_only and full. Document commands in commands.md. In [9.4](step_09/checkpoints.md#94-coordinator-execution-and-interrupted-scan-safety), share execution between `run_ingestion()` after job creation and the worker after atomic claim. Keep phase sequencing shared and delegate resource operations to existing article handlers. Extract common HTML processing incrementally when adding tags or verse explanations. Handle interrupted scans in the same checkpoint. Persist mode before work. Validate the locked job state before writes. Continue directly to 9.8. Keep the protected enqueue route nonblocking in development and production. Disable Dramatiq execution retries. Persist the first job-level failure as FAILED and require manual replacement. Manual delivery recovery is unlimited with a per-job cooldown.

The protected jobs landing page and shared dashboard layout landed after 9.2F.4G to support login and logout. Finish the list and start action in 9.8, then detail, active-only polling and actions in 9.9. Review each static template before integration. The list, detail, data reads, polling and management controls remain pending. Use existing PostgreSQL data exclusively, without new columns or tables.

After dashboard integration, verify the worker has stopped before repairing an abandoned RUNNING job in 9.12. Preserve pending cancellation. Otherwise mark FAILED before a separate manual replacement. Verify repair via Postman and dashboard. Finish Step 9 with the 9.13 handoff. Run focused checkpoint tests and essential safety checks in Step 9. Reserve comprehensive integration, interruption and regression coverage for Step 10.

### 10. Test workers, recovery, and the manual trigger

Verify [configured timing](spec.md#background-task-timing) overrides and default 60-second eligibility and cooldown boundaries across restarts, unlimited manual delivery recovery, concurrent requests, cancellation before pickup and during atomic work, and separate replacement histories. Verify that the first job-level error ends execution, no delayed retry is published, duplicate deliveries are ignored and only manual replacement creates a new job. Race two deliveries and verify one claim. Check graceful shutdown, no startup sweep, no automatic takeover and manual repair only after confirmed termination.

Exercise the real jobs route, session expiry, responsive navigation and logout with locally built assets. Test login throttling, session expiry, revocation, cookie flags, CSRF, redirects, private API denial, session store outages and public access without cookies. Verify reusable confirmation dialogs for all management actions without credential prompts, explicit mode selection, 20-row pagination, phase indicators, failure filters and configurable polling. Test direct and dashboard recovery of the same job, invalid credentials, stale eligibility, duplicate clicks, and redaction of credentials in logs and rendered content. Verify private pages and fragments, redaction, progress accuracy, manual list refresh, active-only detail polling, job isolation, missing evidence, timestamp ordering, polling and terminal polling shutdown with a fixture worker in Compose.

Test interruption at each boundary and chunk_only followed by embed_only without another IOQS request. Verify direct full ingestion and two consecutive sync-only runs followed by full ingestion using deterministic IOQS fixtures, mocked embeddings and disposable PostgreSQL. Check distinct job histories, terminal timestamps, no OpenAI calls during sync-only, unfinished items on unchanged articles, latest-version indexing, deletion safeguards, no duplicate generations and no overlapping jobs. Check migration upgrade, downgrade and schema drift.

Verify the article task rejects a job for another resource before writes and leaves unrelated jobs and checkpoints untouched. Verify all five explicit manual modes, rejection of missing bodies and missing or invalid modes before admission, the inline full default and recovery without unintended indexing. Add tests for enqueue behavior, job status and counters, duplicate delivery, overlapping scans, abandoned jobs, protected repair, and manual replacement after the mirror write. Verify failed builds are picked up independently of article timestamps and that both development and production accept valid authorized enqueue requests and reject requests lacking either valid credential and cookie mutations lacking valid CSRF before job creation or dispatch. Run a worker integration check using PostgreSQL and Redis.

Interrupt synchronization after a committed page. Verify preserved history, no deletion or indexing on the incomplete job and a fresh scan from page 1 after repair and replacement. Interrupt local processing and verify the old ID cannot restart. A new job reuses eligible article milestones. Verify late results cannot modify terminal jobs.

### 11. Synchronize real IOQS articles locally

Start Compose and submit `sync_only` through the protected local HTTP trigger. Monitor the worker and record the job ID and outcome.

### 12. Verify the local mirror

Compare observed IDs, original HTML and lifecycle metadata with IOQS. Require completed coverage and a nonempty local mirror. Repeat sync-only and verify separate reports, unchanged identities and pending states, and no new embeddings. Record counts and a representative upstream ID before diagnostics.

### 13. Implement article diagnostics

Follow the [diagnostics specification](spec.md#51-ioqs-article-diagnostics).

**Manual walkthrough** — Start each corpus validation, upstream ID lookup and IOQS paste-and-preview page with its complete static UI. After review, implement the corresponding FastAPI routes. Use one read-only validation service and a shared RTL comparison view. Use the [shared page wrappers](spec.md#html-pages-and-feature-ownership) with article-owned templates. Reuse the existing template conventions and [frontend build](../commands.md#frontend-assets). Make the active navigation item page-specific when adding editorial links. Verify Alpine.js and HTMX interactions. Provide authenticated team access in production alongside local use.

Implement [chunk diagnostics](spec.md#chunk-diagnostics) for upstream ID lookup and draft preview with an optional title. Run production chunking in memory on sync-only data. Show every chunk in JSON and HTML with `chunk_index`, `content`, `embedding_input`, `token_count`, `section`, `start_offset`, `end_offset`, `source_id`, `upstream_id`. Compare readable and embedding text side by side with highlighted prefixes, both token counts, budget and validation results. Link corpus findings to the detailed lookup.

Implement the editorial [failure review](spec.md#failure-review-by-phase) with a PREPARE-first queue and IOQS handoff.

### 14. Test diagnostics and validate the local corpus

**Verification** — Test mixed outcomes across batches, per-article failure isolation, missing IDs, offset accuracy, safe HTML rendering, draft editing and resubmission, oversized input, malicious textarea markup, and authorized and denied production requests. Verify the draft preview and existing-article lookup by upstream ID display all stage outcomes, internal tools, HTML changes, classification evidence, passage metadata and actionable findings. Compare the lookup’s JSON and HTML results for equivalent detail. Inject a processing exception in each workflow and check that prior results and the technical traceback remain visible without leaking secrets. Verify draft HTML stays out of logs and caches. Verify no writes or external requests. Run against the local mirror, inspect representative comparisons and record coverage, counts, warnings and unresolved failures in the tracker. An empty mirror means corpus coverage remains unverified.

Verify every chunk and field in JSON and rendered HTML for mirrored articles and drafts, including `chunk_index`, `content`, `embedding_input`, `token_count`, `section`, `start_offset`, `end_offset`, `source_id`, `upstream_id`. Compare against production chunking and the shared input builder. Test absent IDs and headings, optional titles, repeated Arabic text, escaped prefixes, overlap, exact budget and overflow, invalid offsets, empty results and current-rule reconstruction. Check corpus summaries and links. Verify sync-only articles work without stored chunks, external calls or writes.

Test every editorial failure path against the matrix. Verify grouping, counts, navigation, safe copying and successful draft revalidation. Include repaired HTML and expected skips as controls.

### 14B. Give the IOQS team access to article diagnostics

After Step 14 passes, configure a named Cloudflare Tunnel on a dedicated HTTPS diagnostics hostname pointing to the local Compose app. Require authenticated IOQS team access before exposing any route. Allow only login, logout, the editorial diagnostics pages, their API and required static assets. Before exposure, add a validated editorial landing page to the login return policy. The current jobs-only redirect and navigation lead to blocked paths. Set APP_PUBLIC_ORIGIN to the HTTPS diagnostics origin and verify sign-in, local assets, logout and denied jobs access through the tunnel. Deny all other paths. Verify authorized corpus validation, upstream ID lookup and private draft preview. Test anonymous and unauthorized denial, blocked ingestion and reports, and draft privacy. Record the URL, availability window, access checks and shutdown procedure. Keep the host awake during testing. MCP testing follows in Step 20.

## Phase 4 — Article context retrieval and FastAPI

### 15. Implement the stateless article retrieval service

**Manual walkthrough** — Retrieval service → request validation and retrieval settings → model-aware article queries → deterministic ranking and filtering → result schema and citation metadata assembly.

Resolve the active registry configuration for the query and constrain search to its exact ID, including when two rows share dimensions. Accept the search query on each request. Search compatible vectors from complete generations of live articles. Bound candidate search and returned chunks, apply relevance and deduplication, and return the ranked list. Include chunk text and ID, local and IOQS article IDs, title, absolute article and chunk URLs, generation ID, chunk position or section, embedding configuration, and retrieval configuration version. Include rank and retrieval score for debugging and identify the score metric or ordering convention. Keep each request independent of prior requests.

### 16. Test article retrieval and traceability

Add tests for Arabic queries, deterministic ranking, compatible vectors, deleted and incomplete source exclusion, bounded results, deduplication, empty results, and metadata accuracy. Verify a returned chunk can be traced back to its article, generation, and embedding configuration. Run search against a PostgreSQL fixture corpus.

### 17. Implement FastAPI retrieval, article citations and ingestion reports

**Manual walkthrough** — Deliver and review each article, chunk and ingestion report page as a styled static template first. Then follow router registration through the handlers, HTTP adapters and read services. Integrate the reviewed templates with Jinja2, HTMX and Alpine.js within the same page checkpoint. Use the standard entry-point workflow for JSON-only retrieval.

Expose the context retrieval service for testing and serve the full sanitized article and a direct citation view for each chunk. Support RTL Arabic and direct links from ChatGPT, with clear status for removed or superseded passages. Keep the local endpoint for triggering ingestion separate.

Serve a per-job HTML ingestion report from the Step 5 persisted history, following [the report specification](spec.md#64-article-ingestion-reports). Include the summary, coverage, and all nine title and count sections.

### 18. Test the FastAPI endpoints

Add HTTP tests for results and metadata, input validation, empty results, and citation pages, including deleted sources and sanitized HTML. Run an integration check from the manual scan trigger through retrieval, then follow both returned URLs and verify the full article and the exact cited chunk. Check RTL rendering and unavailable historical chunks.

Test report lookup by job, missing jobs, all nine sections, derived totals, empty and partial scans, escaped Arabic titles, and historical rendering after source changes or deletion.

## Phase 5 — MCP context tool and ChatGPT

### 19. Implement the MCP context tool

**Manual walkthrough** — FastAPI mount and lifecycle → MCP server and connection access configuration → feature tool registration and handler → tool input and output adapters. Include deployment configuration.

Expose one article context tool to ChatGPT. Accept a query and return the same ranked chunk list and metadata as FastAPI. Keep MCP and the FastAPI retrieval and RAG test endpoints public. Verify access without cookies or an Authorization header. The tool stores no chat state and performs no answer generation. Keep ingestion operations outside its tool surface.

Include the [clickable source line requirement](spec.md#article-and-chunk-citation-pages) in the tool instructions. Reuse the Step 17 article and passage screens.

### 20. Test MCP and verify ChatGPT integration

Trigger full ingestion and verify retrieval locally. Use the Step 14B tunnel setup with a separate MCP hostname restricted to MCP and required citation paths. Verify public HTTPS citations, anonymous MCP access and denial of diagnostics, ingestion and reports before ChatGPT testing. Record team feedback and any access limitations.

Add tests for discovery, tool invocation, input validation, error handling, and payload parity with FastAPI. Use a real MCP client to retrieve context for an Arabic query and verify the provenance and both absolute citation links. When ChatGPT access is available, verify that ChatGPT can call the tool and use the returned passages to answer. Start evaluating retrieval quality once the tool is usable. Record representative Arabic queries, expected supporting passages, and misses for the Step 22 formatting comparison.

In ChatGPT, test multiple articles, multiple chunks from one article and empty results. Compare the visible source lines with every returned resource. Open each link and verify the correct article or exact passage and generation. Record missing or non-clickable links as failures. If ChatGPT access is unavailable, mark this check unverified.

### 20B. Deploy to EC2 and transfer PostgreSQL

For the Step 20B release, verify the [frontend build](../commands.md#frontend-assets) matches the tracked src/static files. Smoke-test CSS, JS and WOFF2 responses from the image.

After Step 20, write and follow a step-by-step guide in `docs/deployment.md`. Record the verified commands without credentials.

1. Size and provision a single Ubuntu EC2 instance with persistent storage. Restrict SSH to administrators, install Docker Compose and pull the tested GitHub revision using a read-only deploy key.
2. Inject production variables at Compose invocation from securely loaded shell values. Configure the production HTTPS base URL and Cloudflare proxy per [the deployment requirements](spec.md#deployment-and-data-transfer). Check origin reachability and host filtering. The current loopback-only API binding needs an explicit ingress path.
3. Start only PostgreSQL and a fresh Redis service. Match the local PostgreSQL 17 and pgvector versions. Prepare an empty target database and verify its identity before restoring.
4. Pause local ingestion, drain workers and confirm no active jobs remain. Verify the source contains only intended data. If fixtures are mixed in, prepare a clean copy and validate it first. Record source counts, Alembic revision, embedding configuration and a sample Arabic retrieval result.
5. Export a custom-format `pg_dump`. Transfer it over SCP, compare checksums and run `pg_restore` with error stopping and production ownership. Restore the schema before applying any outstanding Alembic migrations. Keep the source intact and retry failed restores in a fresh empty target.
6. Compare counts, revision, vector dimensions, generation completeness and sample retrieval with the source at the same revision. After restore verification and migrations, run `python -m src.core.seeders.system` before starting services. Repeat after upgrades on later releases. Start the production API and worker, then verify health, MCP discovery and invocation, production citation URLs and denial of development routes. Verify encrypted origin transport, authorized IOQS access to all Step 13 diagnostics and denial of anonymous access. Confirm no re-embedding was needed.
7. Secure or remove temporary archives after verification. Document backups, restore rehearsal, rollback and routine releases using Git, Alembic and Compose. Preserve the production volume. Record cutover results before Step 21.

## Phase 6 — Optional agent-based HTML formatting

### 21. Implement optional heading enhancement

Follow the [agent contract and examples](spec.md#agent-input-and-output) after Step 7 classification and before passage extraction. Keep enhancement disabled by default. Skip placeholders. Check PostgreSQL for a compatible validated result before sending the IOQS title and complete numbered sanitized blocks to one DeepInfra model. Request only a strict JSON heading plan.

Have Python enforce the three main heading cases, insert generated section titles or promote existing headings and preserve all other structures. Track editorial provenance. Apply [verbatim verification and fallback](spec.md#verbatim-preservation-and-publication) with at most one retry. Defer deeper heading generation and body restructuring.

Extract passages, offsets, chunks and embeddings from the selected HTML. Publish it atomically in `articles.cleaned_html` with the matching generation. Preserve raw HTML, IOQS title and historical citations. Support a controlled first pass, stale result rejection and rollback to deterministic indexing.

### 22. Verify heading enhancement and evaluate retrieval

Mock DeepInfra and reproduce the [input, plan](spec.md#agent-input-and-output) and [rendered example](spec.md#target-article-html-structure). Test absent, identical, different and multiple main headings, matching ordinary paragraphs, empty sections, introductions, promotion and insertion. Preserve existing nested headings, lists, tables and quotations. Reject malformed plans, invalid IDs, unsafe targets and markup. Verify provenance and fail on even a single unauthorized character change, including whitespace, punctuation, diacritics and Quranic symbols. Test omissions, duplication and reordering, including changes to promoted source headings.

Check disabled mode, placeholders, oversized inputs, timeouts, one retry, deterministic fallback and cache invalidation. Verify no calls on compatible reuse, chunking or embedding changes alone, synchronization, diagnostics or retrieval. Test stale and concurrent writes, unchanged source fields, atomic publication, offsets, token limits, historical citations and rollback. Run the full suite.

Repeat the [20-article audit](chunking_experiment.md#cleaning-and-passage-extraction-audit) with enhancement off and on using identical Step 20 Arabic queries, retrieval settings and chunk budgets. Review generated claims and section boundaries manually. Record verbatim results, heading errors, passage continuity, retrieval relevance, citation precision, fallback rate, tokens, actual cost and latency. Require 100% verbatim preservation, zero unsupported claims in the reviewed sample and meaningful retrieval gains without compromising citations before recommending default enablement. Document the decision.

## Phase 7 — Production scheduling

### 27. Implement the production scan schedule

**Manual walkthrough** — Scheduler entry point → startup lifecycle and APScheduler registration → schedule settings and scan callback. Include production Compose wiring. Add a lightweight periodic recovery monitor alongside scheduling. Discover eligible unstarted queued jobs only and call the same recovery service as the manual POST. Keep this separate from creating scheduled scans. Never recover or replace FAILED jobs automatically. Reassess execution retries here only with explicit approval.

Register the article task only for this milestone. Add separate registrations for tags and verse explanations when their workers are available. Configure a single scheduling owner with an explicit timezone and interval. Use the existing enqueue operation, with exclusive admission and atomic claims.

### 28. Test scheduling

Verify the monitor recovers eligible jobs after restart, leaves RUNNING and terminal jobs untouched, and safely handles concurrent manual recovery without duplicate execution. Add scheduler tests for registration, configured interval and timezone, startup behavior, and the shared enqueue path. Run a Compose smoke check that shows one schedule owner and one successful fixture-backed job through the worker. For initial scheduled runs, report progress on request using read-only PostgreSQL checks only.

## Later resource milestones

Add a dedicated Dramatiq task for tags and another for verse explanations at their respective milestones. Reuse the common workflow behind each entry point. Test concurrent runs across resources, same-resource exclusion, independent replacement and recovery, and isolated reports and deletion decisions with overlapping IDs.

Compare the new resource with the article pipeline stage by stage, including HTML formatting, chunking, embeddings, publication, diagnostics, retrieval and citations. Extract only confirmed common behavior. Move article callers onto each extracted operation and run article regressions before connecting the next resource. Verify that resources sharing IDs cannot affect one another. Extend the same process to the third resource.


When work begins on tags or verse explanations, follow the [shared scanning plan](spec.md#shared-scanning-for-later-resources). First verify the new API, then extract the common workflow from the article scanner and run the article regression suite before adding the new handler. Repeat the comparison for the third resource. This work is outside the current article milestone.

## Completion criteria

The MCP milestone is complete when the manual endpoint can trigger ingestion, FastAPI exposes the article context for testing, and ChatGPT can retrieve traceable chunks through the MCP tool. Verify scheduled ingestion in Steps 27–28 after monitoring passes using the same ingestion service. Record test results and any external access blocker.
