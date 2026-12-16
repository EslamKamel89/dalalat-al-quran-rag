# Articles RAG Progress

Track the [approved master plan](master_plan.md). Record completion dates as YYYY-MM-DD and link to test results or other verification where available. Use the notes below for divergences and decisions.

| Step | Phase | Work | Status | Completed | Verification or blocker |
| ---: | ---: | --- | --- | --- | --- |
| 1 | 1 | Implement the project runtime | Complete | 2026-12-10 | Manual runtime handoff applied and inspected. |
| 2 | 1 | Test the project runtime | Complete | 2026-12-10 | All 13 tests passed on the existing Python 3.12 virtual environment and a fresh Python 3.13 virtual environment, including both Compose configurations, disposable stack startup, and startup diagnostics. |
| 3 | 1 | Implement async persistence and the article schema | Complete | 2026-12-14 | Manual handoff verified, including the separate vector extension revision and generated article schema revision. |
| 4 | 1 | Test migrations and storage | Complete | 2026-12-14 | All 15 tests passed. Fresh PostgreSQL migrations had no Alembic drift. Verified async storage, identity and registry uniqueness, generation history, and exact search across 3,072- and 3-dimensional configurations. |
| 5 | 2 | Implement the IOQS client, mirroring and durable scan history | Complete | 2026-12-15 | Applied the mirror service, durable jobs, report reconstruction and automatic deletion (revised 2026-12-16). Revision `826905648d0f` passed upgrade, downgrade, re-upgrade and Alembic drift checks on disposable PostgreSQL. Verified in Step 6. |
| 6 | 2 | Test the IOQS client, mirroring and durable scan history | Complete | 2026-12-15 | `.venv/bin/python -m pytest` passed all 50 tests including 35 new cases. Verified migrations, pagination, lifecycle, cleanup, atomic rollback, replay, historical reports, resource isolation and deletion review. Two existing SQLModel deprecation warnings in the embedding repository. Separate [live IOQS page check](data_api_ssot.md) passed. |
| 7 | 2 | Implement cleaning, chunking, and indexing | Pending | — | — |
| 8 | 2 | Test cleaning, chunking, and indexing | Pending | — | — |
| 9 | 3 | Implement background execution, leases, recovery and the local trigger | Pending | — | — |
| 10 | 3 | Test workers, lease recovery, checkpoint resume and the local trigger | Pending | — | — |
| 11 | 4 | Implement the stateless article retrieval service | Pending | — | — |
| 12 | 4 | Test article retrieval and traceability | Pending | — | — |
| 13 | 4 | Implement retrieval, citation and ingestion report endpoints | Pending | — | — |
| 14 | 4 | Test FastAPI endpoints and HTML ingestion reports | Pending | — | — |
| 15 | 5 | Implement the MCP context tool | Pending | — | — |
| 15B | 5 | Prepare local team testing through Cloudflare Tunnel | Pending | — | — |
| 16 | 5 | Test MCP and verify ChatGPT integration with the team | Pending | — | — |
| 16B | 5 | Deploy to EC2 and verify the one-time PostgreSQL transfer | Pending | — | — |
| 17 | 6 | Implement the production scan schedule | Pending | — | — |
| 18 | 6 | Test scheduling | Pending | — | — |
| 19 | 7 | Implement the selected retrieval improvement | Pending | — | — |
| 20 | 7 | Test the retrieval improvement | Pending | — | — |

## Notes

- 2026-12-16, Steps 5–6 and 9–10. Treat zero-total IOQS responses as upstream failures to prevent accidental deletion of the entire mirror. Client validation rejects them before any checkpoint. Finalization also requires a committed article action. Worker recovery must preserve both checks. Failed scans publish no missing records and allow a fresh scan. `.venv/bin/python -m pytest -q` passed 54 tests and 4 subtests in 56.79s with two existing SQLModel warnings. Verified preservation of indexed content, retry, and deletion after nonempty scans.

- 2026-12-16, future tag and verse explanation ingestion. Defer [shared scanner extraction](spec.md#shared-scanning-for-later-resources) until the second API is understood so its actual guarantees guide reuse. Adapt and regression-test articles first, then add each resource handler. Step 7 remains unchanged.

- 2026-12-16, Steps 5–6, 9–10 and 13–14. The user requested automatic deletion to remove the manual review step. This supersedes earlier review decisions. Finalization now deletes missing articles and their derived content after full validation and locked snapshot checks. Recovery must preserve those checks. Reports keep the Missing section as history, with no deletion action. Prior reports are never replayed for deletion. The original empty-inventory behavior was superseded by the safeguard above. IOQS coverage remains unverified. Verification with `.venv/bin/python -m pytest -q` passed 51 tests and 4 subtests in 59.84s with two existing SQLModel warnings. Disposable Compose PostgreSQL covered cleanup, empty inventories, replay, reappearance, timeout and atomic rollback on snapshot conflict.

- 2026-12-16, Steps 15B–17. Test the local MCP server with the team through a named Cloudflare Tunnel before provisioning EC2. After Step 16, deploy with GitHub and Compose using runtime variables and Cloudflare Flexible SSL subject to the origin security checks in the spec. Transfer verified PostgreSQL data once to reuse existing embeddings and avoid a second initial scan. Preserve production data across releases and begin scheduling after cutover.

- 2026-12-16, Step 7 and later manual implementations. Deliver one focused batch at a time. Wait for the user to apply it, review the actual changes, then generate the next batch so edits made during implementation propagate to later code. Review the final batch before paired testing.

- 2026-12-16, Step 7 and later implementation steps. The user prefers to build each feature in execution order so the purpose of each helper is clear when introduced. Start with the entry point and a few TODOs, then complete each branch down to its leaves before moving to the next TODO. Step scope and testing order stay unchanged.

- 2026-12-15, Step 5. The user authorized direct implementation to finish the existing working tree against the revised ERD. The inline service serializes article scan admission and deletion review. Reopening a job returns its saved report. Step 6 awaits confirmation, and Step 9 owns recovery of interrupted jobs.

- 2026-12-15, Steps 5–6 and later resource milestones. Keep `source_type` on both jobs and items so a future job can contain several resources with overlapping IDs. Use historical `source_id`, shared `mirror_action` and the item key `(job_id, source_type, upstream_id)`. Step 6 verifies isolation across types. Mixed execution will require per-resource checkpoints, coverage and leases.

- 2026-12-15, Steps 5–6, 9–10 and 13–14. Durable history moved to Step 5 because each page must commit its mirror changes, report items and checkpoint atomically from the first scan. Step 6 verifies failure isolation, replay, reconstruction, historical titles and latest-inventory deletion eligibility. Step 9 reuses the tables for leases, Dramatiq, Redis, recovery and the local trigger. Step 10 tests worker recovery. Steps 13–14 render and test all nine report sections from persisted history. This supersedes the earlier persistence schedule.
- 2026-12-15, Steps 5–6, 9–10 and 13–14. Detailed scan reports require immutable article titles, identities and actions so counts can be derived and history survives later edits and deletions. Steps 5–6 collect and test committed items and titled missing candidates. The initial plan assigned persistence to Steps 9–10. The revised schedule above moves it to Steps 5–6. Steps 13–14 implement and test the HTML report alongside the other FastAPI pages.
- 2026-12-15, Steps 5–8. The user approved automatic restoration when a fresh IOQS scan returns the same soft-deleted article ID with explicit `deleted_at: null`. This lets articles reenter retrieval even when IOQS leaves `updated_at` unchanged. Steps 5–6 restore the existing row and verify pending state. Steps 7–8 rebuild and verify fresh chunks and embeddings before retrieval resumes.

For each divergence or new decision, record the date, step number, what changed, why, and which later steps or specification requirements it affects.

- 2026-12-14, Steps 3 and 4. The applied ERD and migration use nullable integer columns for `series` and `parent` and omit `created_by`. The mirror stores the selected numeric series fields. Step 5 should follow these types and omit the creator field.
- 2026-12-14, Step 4. The standalone PostgreSQL test project uses an ephemeral loopback port to run the local async Alembic and SQLModel paths. The same full-suite command manages startup and teardown. Exact L2 search passed with mixed vector dimensions, and SQLModel issued two deprecation warnings for `AsyncSession.execute()` in the vector repository.

- 2026-12-13, Step 3 schema decision. Store `articles.upstream_id` as PostgreSQL `bigint` to preserve the integer ID returned by IOQS. This applies to the Step 3 model and migration, Step 4 storage tests, and Step 5 mirroring.

- 2026-12-12, Step 3 schema decision. Articles come exclusively from IOQS, so `upstream_id` is unique by itself. Omit `lang_id` and `file` from the mirror. Preserve `seq`, `series`, and `parent` as series metadata and retain `enabled` as supplied by IOQS. These choices apply to the Step 3 model and migration, Step 4 storage tests, and Step 5 IOQS mirroring.

- 2026-12-08, Step 1. The handoff replaces the workstation dependency export with direct runtime dependencies so the same manifest installs on macOS and in Linux containers. The proposed `/health` route checks API liveness. Step 2 will check service startup separately, and Step 3 will enable the `vector` extension through migrations.
- 2026-12-10, Step 1. The applied handoff uses the updated dependency export and the shared configuration and diagnostics paths recorded in the spec. Settings read `.env` and process variables, and `APP_SHOW_OPENAPI` controls OpenAPI independently of the selected environment. Later configuration and diagnostics should use these shared modules.
- 2026-12-10, Step 2. The full-suite command in [commands.md](../commands.md) discovers feature-local tests and runs the real-service check in a uniquely named Compose project with disposable volumes and test credentials.
- 2026-12-10, Step 2. At the user's request, the startup diagnostic fix was applied directly. App construction now logs a searchable title and reports the exception type on failure before re-raising.
- 2026-12-10, Step 2. The full-suite entry point moved to a dedicated Compose pytest service. It discovers existing feature tests and uses the Docker socket for the disposable integration stack. Later test steps should extend the same suite. See [commands.md](../commands.md).
- 2026-12-10, Step 2. At the user's request, pytest now runs from the local virtual environment. Integration tests use the base Compose file and a test override to start and remove a separate project without publishing ports. Later integration tests can reuse this setup without a test image or Docker socket mount. See [commands.md](../commands.md).
- 2026-12-12, Step 3 schema decision. Store the current sanitized HTML in nullable `articles.cleaned_html`. Each article has one current copy, so the citation read can use the article row directly. This affects Step 3 storage, Step 4 tests, Step 7 cleaning, and Step 13 citation reads. A qualifying source update clears the old value until sanitization for the new version completes.
- 2026-12-12, Step 3 schema decision. Defer storing `chunking_version` on generations and chunks because the first release uses one chunking configuration. Step 4 continues to test generation tracking, and Step 7 uses the single chunking configuration. Version-driven rebuilds remain later work.
- 2026-12-12, Step 3 schema decision. The ERD declares explicit enums for source type, article indexing status, document generation status, and ingestion job status. This makes allowed values visible for the Step 3 models, Step 4 storage tests, and Step 9 job implementation.
- 2026-12-12, Steps 3 and 9 schema decision. IOQS is the sole upstream, so the schema omits `api_namespace` throughout. Source identities are unique within each resource table, and ingestion leases use `source_type` as their primary key. The storage and worker tests should verify these scopes.
