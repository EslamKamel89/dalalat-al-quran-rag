# Step 7 autonomous implementation queue

Use **`implement checkpoint 1`** through **`implement checkpoint 12`** as separate Codex messages, in order, in the same checkout. Leading zeroes are optional. These are natural-language prompts. Each message authorizes one checkpoint, including its corrections, tests, documentation and staging. The next queued message starts the next checkpoint. Never run two concurrently.

Start at 9B Batch 6C. The reviewed 6B baseline includes shared job creation, active-phase guards, standalone scans, existing-job synchronization, durable inventory handoff and report replay. The coordinator still stops after routing. Verify the live files at every start.

[Queue progress](progress.md) records execution. [Project progress](../progress.md) records step status and decisions. The [spec](../spec.md), [master plan](../master_plan.md), [ERD](../erd.dbml), [API observations](../data_api_ssot.md) and [experiment](../chunking_experiment.md) govern the implementation.

## Execution contract

For this queue only, the user authorizes direct application edits, migrations, tests, fixtures, corrections and documentation. Replace manual copying and pauses for confirmation within the requested checkpoint with implementation and self-review. Retain the other [repository rules](../../AGENTS.md). Do not require a separate authorization prompt.

1. **Resume safely.** Read the queue ledger, project progress, plan, relevant spec and [open issues](../current_step_issues.md). Check the requested number and predecessor. If a prerequisite is blocked or incomplete, report it and leave dependent work pending. Resume an interrupted checkpoint by inspecting its existing edits. For a verified repeat, check the evidence and current state, then report any drift without duplicating changes.
2. **Establish the baseline.** Inspect HEAD, branch, `git status --short -uall`, `git diff --cached`, `git diff` and untracked files. Compare with the last verified index and preserve user edits. Review any new baseline changes before staging them. Never stage secrets or unexplained files. If parallel edits overlap the work, stop and identify the conflict. For the first run include these reviewed queue documents in the baseline. Use `git ls-files --stage | shasum -a 256` for the index fingerprint. Report the final fingerprint in chat to avoid a self-referential ledger.
3. **Trace and implement.** Search [CODEBASE_MAP.json](../../CODEBASE_MAP.json) first, then inspect source, callers and tests. Begin at the feature entry point. Sketch numbered TODOs in execution order, follow each call to its leaves, then finish the entry point. Reuse existing interfaces and adapt to actual changes. Preserve concise fictional data-flow examples, resource separation and safe `pr()` diagnostics. Explain important decisions briefly. No raw payloads, credentials, vectors or embedding inputs in logs.
4. **Verify and correct.** Add regression tests directly. Run focused tests and affected existing suites in the existing `.venv`. Use the repository's isolated Docker Compose PostgreSQL/pgvector fixtures. Mock IOQS and embedding providers. Exercise real commits, fresh-session reads, rollback, stale writes and failure paths where applicable. Fix defects, review the actual correction and rerun checks. Never weaken assertions or mark skipped checks as passed. Use `.venv/bin/python -m pytest -q src/articles/tests/ingestion src/ingestion/tests/storage` as the core ingestion regression command and include additional affected suites.
5. **Reconcile.** Record findings immediately in the issue tracker. Remove only verified fixes. Record lasting decisions with date, rationale and downstream impact. Check affected map signatures and paths against source, validate JSON duplicate keys and scope. Review flows, function groups and status notes in both ingestion map scripts. Run the map commands below before staging, including corrections. Verify source links and distinguish actual calls from planned wiring.
6. **Review and stage.** Review the complete incremental diff, new files and any staged drift. Check whitespace. Update the ledger with scope, verification commands, results, blockers and next action. On success run `git add -A` from the repository root, inspect the staged result and confirm `git diff --exit-code` passes and `git ls-files --others --exclude-standard` is empty. Report pre-existing staged issues separately. Confirm HEAD is unchanged. Mark a checkpoint verified only when its acceptance checks and staging succeed. If blocked, preserve work, record the blocker and exact resume point, and avoid staging incomplete work as a verified baseline.
7. **Handoff.** Report changes, tests, limitations, staging state, fingerprint and next queue command. Stop at the requested checkpoint. No further user confirmation is needed for a queued successor.

```bash
.venv/bin/python scripts/ingestion_map.py
.venv/bin/python scripts/ingestion_map.py --check
```

### Boundaries

- Never commit, push, reset, discard user work, deploy, send external messages, execute live IOQS ingestion or make paid provider requests. Never reset, migrate or write to development or production databases. Use only disposable test resources for database operations. Preserve existing migrations and historical data. Review async Alembic autogeneration against a disposable database before applying new revisions there.
- Keep the queue within Step 7. Run tests throughout, including the final full suite. Leave formal Step 8 and later steps for separate instructions. Do not introduce workers, leases, scheduling, production operations or UI scope. Resume the standard workflow outside this queue.
- The sole non-blocking Step 7 dependency is **unverified IOQS inventory authority**. Retain the risk and its verification action in [project progress](../progress.md) and [API observations](../data_api_ssot.md) when clearing the step tracker. Never claim IOQS confirmed it or relax deletion safeguards. All other open issues block Step 7 closure. Future-checkpoint work does not prevent an earlier independent checkpoint from passing.
- If a required permission, inaccessible service or unresolved product decision prevents completion, try safe alternatives and finish independent checks. Record precise evidence and stop dependent execution. Never infer approval from silence.

## Checkpoints and acceptance criteria

### 1 · 9B–6C · Durable processing transitions

Start at `run_ingestion()` and implement its lifecycle helpers in `src/ingestion/services/jobs.py`. Reuse `get_article_job()`, `is_phase_active()` and `_resolve_phases()`. Implement `finish_processing_phase(session_factory, *, job_id, phase)` and `fail_ingestion_job(session_factory, *, job_id, phase)`. Lock the job, verify the expected active phase, derive the successor from the route or complete with a timestamp. Synchronization retains its specialized inventory transaction. A systemic failure preserves phase and prior work. Ignore stale failure handlers and terminal jobs.

**Verify** all routes, empty passes, wrong or repeated transitions, concurrent completion, failure timestamps, previous observations and attempts, and EMBED_ONLY with incomplete inventory. Leave coordinator wiring to 2.

### 2 · 9B–6D · Coordinator lifecycle

Implement `run_ingestion()` in `src/ingestion/services/ingestion.py`. Resolve the route, start one durable job and dispatch each phase in order. Use `synchronize_articles()` for an existing fresh job. Preserve `scan_articles(job_id=...)` as report replay. Let synchronization own its transition. Create and close IOQS resources only for synchronized routes. Advance local phases only after successful returns. Handle setup errors, systemic failures and cancellation without overwriting a newer phase. Keep unfinished services explicit and fail safely if reached.

**Verify** real SYNC_ONLY and all five routes with PostgreSQL plus deterministic phase substitutes. Assert exact call order, one job ID, no IOQS client for EMBED_ONLY, no false completion and no abandoned running job after handled errors.

### 3 · 9C · Preparation

Complete `prepare_articles()` and `_prepare_article()` in `src/articles/services/indexing.py`. Use bounded keyset batches of live PENDING observations, including unchanged unfinished articles. Sanitize outside long transactions. Lock and revalidate job, phase, inventory, source identity, lifecycle, snapshot and milestone before atomically storing full cleaned HTML, CLEANED or SKIPPED, and report outcome. Record per-item PREPARE errors while preserving PENDING. Advance the cursor past failures. Propagate systemic errors and cancellation.

**Verify** PREPARE_ONLY end to end with mocked IOQS, Arabic and Word HTML, placeholders, stale updates, rollback, retries, empty and multi-batch work. Assert no chunks, embedding client, credentials or provider requests.

### 4 · 9D–1 · Registry and generation schema

Review models and existing migration head. Add nullable unique `embedding_models.configuration_key`, job and generation `embedding_model_id` foreign keys, and generation `source_ingested_at`. Preserve the composite registry uniqueness and plain-text seed. Add a distinct selectable row with key `openai-large-v1`, provider `openai`, model `text-embedding-3-large`, dimensions 3072, version `"1"` and configuration `{"encoding":"cl100k_base","max_input_tokens":8192,"input_format_version":"v1"}`.

**Verify** reviewed new revisions on empty and populated disposable databases, historical compatibility, invalid foreign keys, selector uniqueness, safe downgrade protection, re-upgrade and Alembic check. Scope seed tests by configuration. Reconcile the ERD. Do not edit earlier revisions.

### 5 · 9D–2 · Resolve and pin embedding configuration

Build a typed registry resolver and job pinning operation using existing retrieval models and ingestion services. Validate provider, model, dimensions, encoding, input limit and format. Resolve once per relevant job and reuse the pinned row for FULL and recovery. EMBED_ONLY selects separately and reports incompatible builds. Preserve historical row identity. Keep credentials in settings and asynchronous resources out of global caches.

**Verify** malformed or missing configurations, unsupported formats, model limits, concurrent pinning, selector changes, reuse across phases and no provider initialization during resolution.

### 6 · 9E · Dynamic tokenization and corpus verification

Thread selected encoding, limits and format through tokenization, passage splitting, chunk assembly and deterministic `build_embedding_input()`. Cache tokenizers by encoding. Preserve draft identities, exact readable offsets, graphemes, section boundaries and adaptive overlap. Count the full prefix toward 640 tokens with a 64-token overlap target. Resolve the tracked chunking docstring whitespace.

**Verify** tokenizer isolation and boundary cases. Run the public chunker on [the saved corpus](../ioqs_articles_sample.json). Compare 20 articles, 1,865 passages, 35 groups, 397 chunks, 216,875 tokens, maximum 640 and 360 overlapping chunks. Require zero offset, budget, section or meaningful coverage violations. Investigate differences. Distinguish simulation and measured production results in the experiment notes.

### 7 · 9F · Persist inactive chunk generations

Complete `chunk_articles()`. Select live CLEANED observations in bounded local ID order. Extract from stored HTML using pinned configuration. Revalidate under locks and atomically store an inactive BUILDING generation with model and source timestamps, expected and persisted counts, ordered chunks, sections, token counts, offsets and CHUNKED milestone. Keep embedding inputs transient. Record individual CHUNK failures and retain CLEANED. Prevent duplicate or stale builds across replacement, deletion and restoration.

**Verify** CHUNK_ONLY without provider credentials, multi-batch retries, rollback, snapshot races, duplicate attempts, source ownership and invisibility of incomplete builds.

### 8 · 9G · Provider adapter and resource lifecycle

Introduce a typed asynchronous adapter using the pinned LangChain OpenAI dependency and injectable test substitutes. Create one client per embedding phase with eligible work. Respect configured timeouts, concurrency and batch limits. Preserve exact prefixed inputs without silent splitting, truncation or recombination. Explicitly close owned resources on all exits.

**Verify** lazy credentials, no client for empty work or local phases, single-client reuse, exact input forwarding, timeout, malformed responses, failure and cancellation cleanup. Mock all provider traffic.

### 9 · 9H · Cross-article embedding and vector storage

Implement bounded discovery of current CHUNKED generations for FULL and EMBED_ONLY. Create independent local-only items without IOQS observations. Match pinned registry, source identity and local timestamp. Reconstruct inputs and batch missing vectors across articles. Preserve generation, chunk and job ownership through concurrent responses. Validate response indices, counts, dimensions and values using `validate_vector()`. Revalidate before idempotent writes. Keep partial builds inactive and CHUNKED. Separate item failures from systemic errors.

**Verify** mixed articles, reordered responses, missing or duplicate results, incompatible builds, bounded concurrency, partial writes, stale results and retries that reuse valid vectors. Prove earlier job history stays intact.

### 10 · 9I · Atomic activation

Implement generation validation inside the publication transaction. Lock and recheck the running EMBED job, item identity, current live article, source timestamps, CHUNKED milestone, model ID and BUILDING generation. Require complete unique chunk ordering, correct ownership and counts, and exactly one valid compatible vector per required chunk. Atomically mark COMPLETE, publish the active pointer, set INDEXED and clear the matching failure. Preserve historical metadata.

**Verify** incomplete or incompatible generations stay invisible, concurrent replacement/deletion/restoration invalidates prior work, activation rollback leaves no partial publication, and retries preserve valid results and citation metadata.

### 11 · 9J · End-to-end integration and reporting

Finish the coordinator and phase services. Remove unfinished Step 7 execution placeholders. Reconstruct historical reports with local-only work separate from IOQS observations and inventory inapplicable for EMBED_ONLY. Retain successful milestones on item failure and record the failed phase. Recheck cancellation, terminal handling, cleanup and empty passes.

**Verify** all five modes through the real coordinator using fixture IOQS and deterministic vectors. Cover direct FULL, CHUNK_ONLY followed by EMBED_ONLY, unchanged incomplete items, empty work, placeholders, partial failure and retry, replacement, deletion and restoration. Assert dataset-wide barriers, one configuration per relevant job and no premature publication.

### 12 · Final Step 7 audit and handoff

Review the entire staged implementation against the spec, master plan, ERD and issue tracker. Use the implementation verification skill if available within this scope. Audit locks, resource lifetimes, retry behavior, privacy, stale work, migration safety, deletion safeguards and remaining placeholders. Add missing regression coverage and correct defects. Reconcile all eligible source declarations in the codebase map, both ingestion map scripts, generated HTML and experiment notes.

Run `.venv/bin/python -m pytest -q` from the repository root, repeat disposable migration checks, rerun the corpus measurements, verify both maps and run `git diff --cached --check` after staging. Re-run affected checks after corrections. Do not claim formal Step 8 completion.

**Close** Step 7 only after required checks pass and all blocking findings are verified resolved. Preserve the IOQS authority risk as described above, reset the tracker per repository instructions and record the actual date and evidence in project progress. Otherwise leave Step 7 in progress. Deliver a consolidated report of changes, deviations, exact results, migrations, development upgrade instructions, remaining risks, manual review priorities, Git state and readiness for Step 8. Leave commits to the user.
