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
| 7 | 2 | Implement cleaning, chunking, and indexing | Complete | 2026-12-19 | All 12 checkpoints verified. Final root `.venv/bin/python -m pytest -q` passed 164 tests and 4 subtests in 153.42s. Disposable migration checks and production corpus replay passed. |
| 8 | 2 | Test cleaning, chunking, and indexing | Complete | 2026-12-19 | Root `.venv/bin/python -m pytest` passed all 180 tests in 151.14s, including 16 added cases. Disposable Compose PostgreSQL/pgvector and mocked IOQS and embedding traffic. No application changes required. |
| 9 | 3 | Finish manual repair and close background ingestion | Complete | 2026-12-24 | [Worker, dashboard and manual repair checks passed](step_09/progress.md#913-verification) |
| 10 | 4 | Public search, question API and private history | Complete | 2026-12-26 | [Main review, regression and operator acceptance](step_10/progress.md#main-review-and-acceptance) |
| 11 | 4 | [MCP server and private ChatGPT integration](step_11/progress.md) | Complete | 2026-12-26 | [Private testing and acceptance](step_11/progress.md#private-testing) |
| 12 | 5 | [AWS EC2 release](step_12/progress.md) | Complete | 2026-12-26 | [Live EC2 deployment and operator ChatGPT test](step_12/progress.md#cutover-and-acceptance) · [Deferred checks](step_12/progress.md#deferred-verification) |
| 13 | 6 | [Generalize the article flow](step_13/checkpoints.md) | Pending | — | Article parity and slimmer MCP evidence |
| 14 | 6 | [Connect tags](step_14/checkpoints.md) | Pending | — | Tag integration and joint EC2 release with Step 13 |
| 15 | 6 | [Connect verse explanations](step_15/checkpoints.md) | Pending | — | Three resources across all interfaces |

## Notes

2026-12-30 · Steps 13–15 · Approved the [shared flow](spec.md#preparing-for-reuse-across-content-resources) to reuse article processing and UI while retaining resource-specific storage and policy. Both new resources follow the [article cutoff and deletion safeguards](spec.md#63-later-resource-synchronization). A missing update timestamp fails their scan. Empty bodies stay mirrored and unsearchable. Preserve article behavior except for the six-field MCP projection and used-evidence citations in Step 13.

2026-12-30 · Steps 14–15 · [Search and MCP](spec.md#multi-resource-retrieval) keep separate rankings and expose partial failures so one unavailable resource does not hide another’s evidence. One question creates one history entry. Deploy Steps 13 and 14 together after tags are complete. Ayat follows with semantic retrieval. Its release timing remains open.

2026-12-30 · After Step 12 · Archived [former Steps 13 and 14](archive/steps_13_14.md) to prioritize connecting IOQS tags and verse explanations. ChatGPT Store publication and AI-assisted HTML cleaning remain unscheduled. Step 12 is the last completed step. The subsequent decisions above assign the new step numbers.

2026-12-26 · Steps 11–12 · Step 11 is complete. The operator chose fresh EC2 ingestion instead of importing the Mac database and deferred the initial backup to prioritize going live. The operator reported triggering ingestion and successfully testing ChatGPT. At the operator’s direction, Step 12 closed with [recovery and acceptance checks deferred](step_12/progress.md#deferred-verification). Production PostgreSQL is authoritative for later releases.

2026-12-26 · Steps 11–14 · Step 11 closed with private ChatGPT testing. Deploy to EC2 first so OpenAI reviews the production endpoint. Former checkpoints 11C.1 and 11C.2 become 13.1 and 13.2. AI-assisted cleaning follows publication in Step 14, preserving the current index for the release. This decision supersedes earlier dated rollout notes.

2026-12-26 · Step 11 · The [current evidence contract](spec.md#article-context-response-for-fastapi-and-mcp) supersedes Step 10’s two response URLs. FastAPI and MCP return only `chunk_url` so every result opens the cited passage. The reader links to the upstream article. MCP clients must read `structuredContent.results` for evidence because the text block now summarizes the match count.

2026-12-26 · Step 11 · The permanent public origin is `https://dalalat.rag-ai.org`. Keep it through the EC2 move so MCP and citation URLs stay stable. See [verification](step_11/progress.md#verification-log).

2026-12-26 · Step 11 · IOQS rejected the widget because it complicated setup. Keep one stateless MCP tool and let ChatGPT present the answer and passage links. This supersedes earlier interface plans. Steps 12 and 13 verify the same tool during deployment and publication.

2026-12-26 · [Step 10 completed](step_10/progress.md#main-review-and-acceptance). All six checkpoints passed. The operator confirmed responsive and interactive browser checks. Final regression passed 475 tests and 28 subtests. The review tightened active-generation citation checks and verified minimal history recording and protected maintenance. B24 retained the approved trade-off of greater evidence coverage for more stored context. The development database already had the history migration. Preserve backend ranking and the article 64 case for later ChatGPT evaluation.

2026-12-25 · Step 11 will delegate [semantic reranking](spec.md#semantic-reranking-by-chatgpt) to ChatGPT through the MCP tool instructions. This lets ChatGPT use conversation context without another backend model or changes to B24. Step 11 checks the published tool instructions and payload parity. Step 12 checks actual answers and citation coverage.

2026-12-25 · Step 10B.2 now supports [ranked passage selection](step_10/progress.md#ranked-selection) through the Python service. [B24](step_10/retrieval_b24_validation.md) is now the default for broader evidence coverage. Public search still uses examples.

2026-12-24 · [10A.1](step_10/progress.md) replaces the root redirect with public Arabic navigation and applies the shared purple theme. Search and reader use fixed examples pending Part B.

2026-12-24 · [10A.2](step_10/progress.md#10a2-verification--2026-12-24) adds private retrieval history with disposable verification. The development database still needs the new migration before using the history pages. Recording remains deferred to 10B.3.

2026-12-24 · [Part A main review](step_10/progress.md#main-review-of-part-a) passed 430 tests and 19 subtests. Both checkpoints are implemented. Browser verification remains open and Step 10 is in progress. Part B has not started.

### Step 10 preparation · 2026-12-24

Moved the shared embedding client, model registry, vector operations and tests from `src/retrieval/` to `src/embeddings/` so ingestion can use them independently of question retrieval. Updated callers, Alembic metadata imports and both maps. Function names, database tables, migration history and embedding behavior are unchanged. The public search, question API and private history screens remain pending.

Full regression passed 424 tests and 19 subtests in 95.64 seconds. Verified 155 code map paths and declarations, regenerated the ingestion map and passed its consistency check.

**2026-12-24 · Step 10 decisions.** The [approved specification](step_10/step_10_spec.md) separates public search from private diagnostics. Autonomous UI and history work precedes reviewed live retrieval batches. To simplify storage, retain ordered chunk IDs and scores with the question instead of snapshots. Current text may change or disappear. Step 11 will record the question sent to MCP through the same boundary. Step 12 keeps the landing page public.

### Roadmap revision · 2026-12-23

The [six remaining steps](master_plan.md#active-roadmap) replace the [earlier proposal](remaining_work_proposal.md). Testing is part of each step. Record passing evidence for every feature before advancing. Missing or failing required checks keep the step open. The former Step 10 worker checks now belong to [9.13](step_09/checkpoints.md#step-9-acceptance-checks).

Keep completed Steps 1–8 and accepted checkpoints through 9.9 unchanged. Earlier dated notes use the previous numbering. Reuse the indexed local corpus, existing dashboard and Cloudflare hostname. Separate editorial tooling, a standalone report and scheduling are deferred. Evaluate AI cleaning before production cutover. No pending step was closed by renumbering.

### Development verification 2026-12-23

**Step 9 remains in progress.** These results supplement the accepted checkpoints. The results provide the development baseline for retrieval.

| Local development run | Verified outcome |
|---|---|
| Reset and initialization | Removed both dummy development volumes before real ingestion. Applied migrations through `ed15d937a583`, checked schema and seeded system models. Initial mirror and jobs were empty. This reset preceded the indexed data and should not be repeated for plan verification. |
| Job 1 · `chunk_only` · 14:50:04–14:50:26 UTC | Dashboard submission completed in 21.99 s. All 28 pages committed, 280 articles inserted, 265 chunked, 15 skipped and zero item failures. All 6,406 expected chunks persisted in 265 building generations. |
| Job 2 · `full` · 15:03:59–15:06:26 UTC | Dashboard submission completed in 147.52 s. All 280 observations were unchanged. No new generations were created. All 265 generations completed and became active. Model 2 (`text-embedding-3-large`, 3,072 dimensions) covered all 6,406 chunks with zero missing vectors or item failures. |

Both jobs completed in one execution attempt with confirmed dispatch. The 15 skipped bodies contained only hyphens after removing markup. IOQS 628 (local 280) is a representative indexed example. Observed coverage does not establish [upstream inventory authority](data_api_ssot.md). Neither standalone `sync_only` nor standalone `embed_only` was exercised in these two real runs.

The [structural audit](chunking_quality.md) checked 28,585 extracted passages and 6,406 chunks. It found no source-slice mismatches, uncovered non-whitespace text or stored counts over 640 tokens. The 8/10 rating is an engineering judgment. Retrieval remains unmeasured. Keep the [12 heading-only cases](heading_only_chunks.md), partial quotations and detached introductions for later evaluation.

**Development access.** The Compose development override publishes `127.0.0.1:8123` to container port 8000. The local public origin was set to `https://diagnostics.rag-ai.org`. The operator reported successful manual checks after the root redirect was added. The dashboard and login suites passed 27 tests. This verifies the operator workflow only. Verify the shared hostname and private route boundaries in Step 11. See [startup and access](../commands.md#development-dashboard-access).

**Main review.** Updated the Compose regression to verify the fixed development port and the configurable production port. Both bind only to loopback. The full suite passed 416 tests and 19 subtests in 84.00 seconds. The disposable override published no API ports.

### Step 9 verification · 2026-12-24

[Manual repair and worker verification](step_09/progress.md#912-manual-repair) passed automated review including disposable Redis and PostgreSQL delivery and a forced stop. The running job card uses one explicit confirmation after independent worker termination checks. Full regression passed 424 tests and 19 subtests. The operator confirmed all remaining [Postman and browser checks](step_09/progress.md#913-verification) passed, completing Step 9.

### Earlier notes

- 2026-12-23 · [Checkpoint 9.9 accepted](step_09/progress.md#checkpoint-99-change-list). Read-only PostgreSQL snapshots separate saved job evidence from current article data without new monitoring schema. Only visible, focused active details poll. Lists share sticky View links and retain manual job refresh. Typed progress and eligibility rules support confirmed actions through existing session-protected endpoints. Step 9 remains open with manual repair next.

- 2026-12-23 · [Checkpoint 9.8 accepted](step_09/progress.md#checkpoint-98-batch-plan). Manual refresh keeps the job list free of polling. One radio selection drives the highlighted phases and confirmation through the production plan, so short labels do not change API modes. Focused Jinja components share the confirmation form and existing authenticated JSON endpoint. Preserve saved IDs on uncertain publication and require explicit refresh. Step 9 remains in progress with 9.9 next.

- 2026-12-23 · Additional [article dashboard](spec.md#read-only-article-dashboard) delivered outside the numbered plan. The protected list and six-tab inspection view use generation-first navigation, on-demand vectors and reconstructed input with historical limitations. The [development demo](../commands.md#one-time-article-demo) is manual and disposable. The latest UI review retained enabled only in details and two plain-text modes for chunks and inputs. IP throttling requires explicit configuration or equivalent proxy limits before external exposure. Step 9 remains in progress with 9.8 next.

- 2026-12-22 · Checkpoint 9.4 accepted · Default Compose startup now includes the worker. A committed claim enters the shared coordinator once. Cancellation lets the current article or page finish and preserves submitted vectors for reuse while preventing new activation. The recovery test reads committed metadata without competing for the row lock. Production recovery locking is unchanged. The [review](step_09/progress.md#checkpoint-94-batch-plan) recorded 298 tests and 19 subtests passing in 79.42s. Step 9 continues with 9.8.

- 2026-12-22 · Step 9.4, refactor R8 · Split article persistence into [inventory and locking](../src/articles/repositories/articles.py), [indexing candidates](../src/articles/repositories/indexing.py) and [generation queries](../src/articles/repositories/generations.py). The inventory repository owns the snapshot shared with indexing. All ten declarations matched the indexed syntax trees. The full suite passed 278 tests and 21 subtests in 72.44s.

- 2026-12-22 · Step 9.4, refactor R7 · The [IOQS client](../src/articles/clients/ioqs.py) retains HTTP requests and page iteration. [Pagination](../src/articles/clients/pagination.py) checks metadata, stable totals, duplicate IDs and final coverage. Existing exception imports and the client validation method remain available. Added an incomplete coverage test. The full suite passed 278 tests and 21 subtests in 73.40s.

- 2026-12-22 · Step 9.4, refactor R6 · [Article routes](../src/ingestion/routes/articles.py) retain HTTP validation and response handling. The [publication service](../src/ingestion/services/publication.py) coordinates admission and publishes committed attempts for new, replacement and recovered jobs. All four endpoint contracts matched the indexed implementation. After updating the authentication test mocks, the full suite passed 277 tests and 21 subtests in 68.79s.

- 2026-12-22 · Step 9.4, refactor R5 · [Article chunking](../src/articles/services/chunking.py) delegates [passage splitting](../src/articles/services/passage_splitting.py) and [range assembly](../src/articles/services/chunk_ranges.py). [Tokenization](../src/articles/services/tokenization.py) now supplies the shared embedding input formatter so each stage can count the same prefixed text without importing the coordinator. The syntax trees matched after two helper renames. The full suite passed 277 tests and 21 subtests in 69.97s.

- 2026-12-22 · Step 9.4, refactor R4 · For 9.4F.1 follow [embedding.py](../src/articles/services/embedding.py) through request batches, [vector_storage.py](../src/articles/services/vector_storage.py) for eligible chunks and committed vectors, and [generation_activation.py](../src/articles/services/generation_activation.py) for publication. All nine functions and `EmbeddingWork` matched the indexed syntax trees after accounting for renames. The full suite passed 277 tests and 21 subtests in 70.72s.

- 2026-12-22 · Step 9.4, refactor R3 · Split article indexing by phase into [preparation.py](../src/articles/services/preparation.py) and [chunk_processing.py](../src/articles/services/chunk_processing.py). Both use `load_article_for_indexing()` from preparation to recheck candidate snapshots. All 11 functions matched the indexed syntax trees after accounting for the loader rename. The full suite passed 277 tests and 21 subtests in 70.50s.

- 2026-12-22 · Step 9.4, refactor R2 · Split ingestion admission and claims, PostgreSQL delivery tracking, job lifecycle and embedding configuration into four service modules. For 9.4D–F import cancellation checks from [job_lifecycle.py](../src/ingestion/services/job_lifecycle.py). All 15 declarations matched the indexed syntax trees. The full suite passed 277 tests and 21 subtests in 72.74s.

- 2026-12-22 · Step 9.4, refactor R1 · Split article synchronization, page writes, reconciliation and scan reports into four service modules for easier navigation. Start 9.4D in [synchronization.py](../src/articles/services/synchronization.py). All 17 moved declarations matched the indexed implementation after accounting for three renames. The full suite passed 277 tests and 21 subtests in 73.19s. The earlier intermittent recovery finding remains open.

- 2026-12-22 · Batch 9.4C approved · Use `IngestionCancelled` to stop at safe boundaries without passing cancellation flags through nested calls. After rollback, the coordinator or standalone scan rechecks the locked job and commits cancellation separately. Reuse this approach for pages, articles and embedding batches in 9.4D–F. The intermittent recovery check remains [open](current_step_issues.md).

- 2026-12-22 · Step 9.3 accepted · The article actor can hand off one committed claim per job. Keep the worker opt-in to protect live deliveries while the coordinator is absent. In 9.4 connect shared execution and verify it in isolation before enabling normal startup.

- 2026-12-22 · Step 9 testing · Share one disposable PostgreSQL server across storage modules to avoid repeating container startup and migration checks. Clone the seeded template per module to preserve committed-data isolation. Keep the dedicated registry migration database and existing per-test resets. The user’s full suite passed all 269 tests in 68.21s after the change, down from 184.56s.

- 2026-12-22 · Step 9 onward · Adopt the [two-discussion workflow](../AGENTS.md#checkpoint-workflow) to remove manual copying while preserving full code review. Temporary discussions implement one checkpoint in reviewable batches and leave it unstaged. The main discussion reviews, maintains context and documentation, stages accepted checkpoints and handles grouped testing and explicit commit requests. This supersedes earlier manual copying and per-batch staging instructions. Paired test steps and manual operations remain in place.

- 2026-12-22 · Step 9 · Share worker infrastructure for future resources and use standard shutdown. Consolidate dashboard work into 9.8 and 9.9 to finish each page after static review. Poll only active details. Keep repair in both clients at 9.12.

- 2026-12-22 · Decision 2C · Share worker infrastructure in 9.3 and phase coordination in 9.4. Keep the tested article handlers intact where possible. Tags and verse explanations also use HTML, so extract common processing helpers when a second resource establishes the required inputs. This keeps Step 9 article-only.

- 2026-12-22 · Steps 9–10 · Use existing PostgreSQL records exclusively for detailed progress and failures. No schema additions, worker activity stream or separate advanced monitoring phase. Share execution in 9.4, reuse management dialogs, poll with HTMX and limit 9.12 to abandoned-job repair. Scheduling stays in Steps 27–28.

- 2026-12-22, Steps 9–10, 20B and 27–28. To simplify single-worker execution, replace planned leases and same-ID resumption with a single atomic job claim. Remove 9.6 and 9.7 without renumbering later work. Preserve locked write checks. Only unstarted jobs can be republished. Confirm worker termination before 9.12 repair and use separate manual replacement for FAILED jobs. No schema migration is needed. This supersedes earlier ownership and resumption notes.

- 2026-12-22, Step 9. Merged 9.5 into 9.4 because interrupted scans use the coordinator’s failure handling and existing manual replacement endpoint. Retain the deletion safeguards and Step 10 interruption tests. Continue from 9.4 to 9.8 without renumbering later checkpoints.

- 2026-12-22, Steps 9–10, 27–28. To simplify worker execution, the owner removed automatic job retries and the three-start budget. The first job-level error ends the job. Operators use manual replacement. Delivery recovery, manual repair, transactional write checks and individual article failures remain separate. Remove the unused retry delay. Reconsider only with approval during scheduling.

- 2026-12-22, Step 9.2 complete. A path-only replacement action lets the server verify the failed article job and select its previous mode. Shared admission prevents overlapping work and preserves historical results. Reuse this action in 9.9. [Focused verification](step_09/progress.md) passed. Worker consumption starts in 9.3.

- 2026-12-22, Step 9 after 9.2F.4G. Added a protected jobs landing page early so login and logout work before monitoring exists. Reuse the dashboard layout and local asset build in 9.8–9.9 and later screens. Steps 13–14B must provide an editorial login destination without exposing jobs. Verify built assets before 20B. No changes to job admission, replacement, worker or scheduling scope. [Review](step_09/progress.md).

- 2026-12-22, Step 9.2F.4G complete. [Focused verification](step_09/progress.md) passed for both management credentials and access denials. Repeat public and dashboard checks on the actual routes when implemented.

- 2026-12-21, Step 9.2F.4F. Shared ingestion routes now accept API headers independently of Redis session checks or browser sessions with CSRF. Logout revokes the current session. Use the cookie-only dependency for dashboard pages and polling in 9.8–9.9. [Verification](step_09/progress.md).

- 2026-12-21, Step 9.2F.4E complete. Public login uses Redis throttling and fixed-lifetime sessions. Replaced global middleware with an ingestion header dependency. Cookie authorization and logout remain in 4F. See [checkpoint status](step_09/progress.md).

- 2026-12-21, Step 9.2F.4D. Reviewed the inert login through public GET /login so the shared layout and theme could be checked before authentication. Keep screens, layouts, components and partials separate. [Verification](step_09/progress.md).

- 2026-12-21, Step 9. Centralize [background timing](spec.md#background-task-timing) in Settings so future worker, API and dashboard code share defaults. Keep recovery grace and cooldown independently configurable. Pass overrides through Compose and use typed application settings in the routes.

- 2026-12-21, Step 9.2F.5A. Cancellation was applied ahead of session work using the existing header guard. Five focused PostgreSQL cases passed. Running jobs retain their phase pending worker handling. See [review evidence](step_09/progress.md).

- 2026-12-21, Step 9. Simplicity comes first. Replace global middleware with [route dependencies](spec.md#administrator-sessions-and-public-access). Keep header or cookie access for shared actions and diagnostic APIs, cookie-only pages and polling, public login and retrieval. Supply full static HTML when needed and integrate within the page checkpoint to reduce manual work.
- 2026-12-21, Steps 9–10. The three-start policy was superseded on 2026-12-22. Replace interrupted scans with fresh jobs to protect deletion safety. Local phase resumption was subsequently dropped. Handle abandoned RUNNING jobs with one manual repair action in 9.12 after dashboard integration and before the 9.13 handoff. These decisions supersede same-job scan replay and extra execution starts.
- 2026-12-21, Steps 9–10. Use PostgreSQL job columns for durable dispatch, recovery and cancellation, including last_recovery_at for restart-safe cooldown enforcement. Manual delivery recovery is unlimited after 60 seconds with a 60-second cooldown. Add protected cancellation and a CANCELLED state. Private list and detail pages use reusable confirmation dialogs for each protected action, configurable polling and filtered failures. See [approved behavior](spec.md#manual-article-job-recovery).

- 2026-12-21, Steps 9–10 and 27–28. The owner chose manual recovery first so operators control retries during worker testing. Expose `POST /ingestion/articles/jobs/{job_id}/recover` directly and from private job detail with session and CSRF checks. Replace automatic discovery in 9.2F.2 with a job-specific check. Add the lightweight periodic monitor alongside production scheduling and reuse the recovery service.

- 2026-12-20, Step 9.2E. Share one `ingestion` queue across articles, tags and verse explanations. The factory `get_ingestion_broker()` reflects this shared responsibility. Future resources add actors to the same queue while keeping separate jobs, claims and recovery state.

- 2026-12-20, Step 9.2D. The API and worker use the internal Compose service redis:6379 and the dalalat namespace. Only connection and socket timeouts are configurable. Keep Redis private and run connectivity checks within Compose. The shared mode resolver is now public as resolve_phases.

- 2026-12-20, Step 9.2C. Use a direct dispatcher import to isolate Redis and Dramatiq configuration, connection management and broker errors from FastAPI. Test the imported function at the route boundary. Preserve the committed job ID on dispatch failure.

- 2026-12-20, Steps 9–10. The owner requires an explicit manual mode to prevent accidental full ingestion. Require a JSON body even for full. Verify HTTP 422 before admission for omitted modes. Inline and scheduled defaults are unchanged.

- 2026-12-20, Steps 9–10. Move monitoring into worker development. Later decisions supersede the original access and progress sources. Keep manual enqueue available in development and production.

- 2026-12-20, Step 7 registry change verified. Both model defaults moved out of the two local Alembic revisions into `python -m src.core.seeders.system` so system data can evolve independently of schema history. Run it after migrations on fresh installs, upgrades and restored deployments. Step 8 fixtures now seed explicitly. Five targeted PostgreSQL tests passed, covering schema-only upgrades, repeated seeds, conflict rollback, legacy vectors and downgrade guards. No development reset required.

- 2026-12-20, Steps 17–20. Require clickable article and passage links for every returned resource so readers can verify answers. Check the rendered ChatGPT response separately from MCP payload tests.

- 2026-12-20, Steps 9–10 and 13–14. Require [phase-by-phase failure review](spec.md#failure-review-by-phase) to speed IOQS corrections. Prioritize blocking preparation errors in editorial diagnostics and verify all recorded failure types in job monitoring.
- 2026-12-19, workflow after Step 8. The owner restored the [manual implementation workflow](master_plan.md#how-to-work-through-the-plan) for Step 9 onward. Start at the feature entry point, provide one focused batch in chat and review the user’s applied changes before continuing. Testing steps retain direct test and fixture edits.
- 2026-12-19, Step 8. Expanded [cleaning and chunking tests](../src/articles/tests/ingestion/test_chunking.py) with deterministic Word-style RTL text, lists, adjacent spans, unsafe and empty input, mixed identities, repeated headings and independent citation and token checks. Added [settings tests](../src/core/tests/config/test_settings.py) for defaults, overrides, invalid limits and credential redaction.
- 2026-12-19, Step 8. The [rebuild regression](../src/articles/tests/ingestion/test_vector_storage.py) checks committed publication state through fresh PostgreSQL sessions. Old vectors disappear before replacement chunking. Partial work and a delayed pre-deletion result stay unpublished. Restoration with the same upstream version requires a new generation with exact citations. This measures active-generation visibility at the storage boundary. Retrieval ranking and endpoint behavior remain later work.

- 2026-12-19, Step 7 closure. Completed implementation through 9J and the final audit. Verified all five modes on disposable PostgreSQL with mocked IOQS and provider traffic. Strengthened activation after finding that a changed earlier chunk could retain the same token count. Check all citations against the locked cleaned source, including section boundaries and coverage. The [sample](chunking_experiment.md) reproduced 397 chunks and 216,875 tokens. All 20 articles published with deterministic vectors. Formal Step 8 remains pending under the normal workflow.
- 2026-12-19, Step 7 handoff. [Development upgrade instructions](local_postgres_reset.md) distinguish the historical disposable rebuild from normal upgrades to 5185606d4d6d. Development state was not queried or modified during the audit. Before a live scan, review the unverified [IOQS inventory authority](data_api_ssot.md). A consistently filtered nonempty response could delete valid articles. Confirm completeness with IOQS and compare with an authoritative inventory. This is the sole approved non-blocking dependency for Step 7 closure and Step 8 entry.

- 2026-12-19, Step 7, 9J. Preserve the coordinator’s job ID return value. Reconstruct mode, phase, pinned model and item failure phase from saved history. An empty EMBED_ONLY job and a rejected empty IOQS inventory both have zero observations and incomplete inventory. Only the synchronized job has inventory_applicable set. Verified all routes with mocked transports, including cleanup during cancellation and report replay after deletion.
- 2026-12-19, Step 7, 9I. Publish each generation in its own transaction after vector storage. Lock the running job, item, live source, generation, ordered chunks and compatible vectors before marking COMPLETE, setting the article pointer and INDEXED milestone, and clearing the matching EMBED failure. Partial builds stay inactive. Independent retries can publish already stored vectors after a rollback without changing citations or earlier job reports.
- 2026-12-19, Step 7, 9H. FULL uses existing observations and EMBED_ONLY creates independent local items. Limit each window to batch size times concurrency, release locks during requests and recheck the pinned configuration and source snapshot before each batch commit. Timeouts and invalid responses fail affected items. Provider setup and database errors fail the job. Retries reuse valid vectors. Job completion still leaves articles CHUNKED and generations BUILDING until 9I implements publication.
- 2026-12-19, Step 7, 9G. The coordinator owns a lazy async embedding adapter for EMBED. LangChain OpenAI 1.8.11 drops response indices during extraction, so its injected endpoint validates and orders the indexed response before returning vectors. Automatic splitting and SDK retries are disabled. The callback accepts a bounded batch of complete strings and returns validated indexed results. Use this callback in 9H. No live or paid traffic was used.
- 2026-12-19, Step 7, verification. The combined run exhausted Docker address pools because each importing module retained a separate disposable project until session teardown. Scope postgres_settings to each module so its network and volume are released before the next module. The combined run passed after this change.

- 2026-12-19, Step 7, 9F. CHUNK_ONLY now persists ordered chunks and an inactive BUILDING generation with both source timestamps, pinned model and counts. The same transaction sets CHUNKED and updates the job item. Individual content failures leave CLEANED for retry. Revision 5185606d4d6d adds document_chunks.token_count for the complete prefixed input without storing that input. Historical rows remain null and downgrade refuses to lose measurements. Embedding must reconstruct the same input and publication remains a separate transaction.

- 2026-12-19, Step 7, 9E. The public chunker and prepared-article helper now require the captured embedding configuration. Tokenizers are cached by encoding. Reject an operational budget above the model limit and unsupported prefix versions. The [production corpus regression](chunking_experiment.md#production-chunker-verification--2026-12-19) reproduced 397 chunks, 216,875 tokens, maximum 640 and 360 overlaps with zero budget, offset, boundary or coverage violations. Use the same pinned configuration for generation persistence and input reconstruction.

- 2026-12-19, Step 7, 9D–2. Resolve the selector once at CHUNK or independent EMBED and retain the immutable snapshot through FULL. Recovery reads the pinned ID. Validate the supported OpenAI large configuration and enforce the chunk budget against its input limit. No provider initialization is required.
- 2026-12-19, Step 7, 9D–2. Added revision ccb67868dc86 for a nullable incompatible_generation_id on job items. Failure phase alone cannot distinguish a model mismatch after replacement. EMBED_ONLY records current incompatible builds in local history and excludes them from IOQS counts. This brings the local report split forward from 9J. Preserve these outcomes in 9H and 9J. Compatible discovery and provider work remain pending.

- 2026-12-19, Step 7, 9D–1. Revision c38ba48d8ef3 follows 071b7cb014c1. Historical job and generation model IDs and local snapshots remain null because they cannot be inferred safely. The plain-text seed stays unselectable. A separate openai-large-v1 row supports prefixed input. Exact configuration collisions abort upgrade to protect ownership. Downgrade requires the unchanged, unused seed and no history in the added fields. Fresh and populated disposable upgrades, protected downgrades, re-upgrade and Alembic check passed. No development database changes. Job pinning follows in 9D–2.

- 2026-12-19, Step 7, 9C. PREPARE_ONLY now completes with bounded batches and atomic HTML, milestone and item updates. ValueError and ParserRejectedMarkup from cleaning mark only that item failed so later rows can proceed. Unexpected exceptions, storage errors and cancellation stop the pass. Unchanged PENDING articles remain retryable. CHUNK and EMBED remain pending.

- 2026-12-19, Step 7, 9B–6D. The coordinator dispatches one job across the selected route. It waits for in-flight job creation and finalization transactions on cancellation to identify the committed phase safely. Report and IOQS cleanup failures after handoff target PREPARE. SYNC_ONLY is operational with mocked IOQS. Other routes still have explicit local placeholders. Replace their pending-error tests with phase-specific regressions as each service lands.

- 2026-12-19, Step 7, 9B–6C. Processing completion rejects stale calls so duplicate finishers cannot advance twice. Stale failure notifications are harmless. Synchronization keeps atomic inventory finalization and its specialized failure history. Coordinator dispatch follows in 6D.

- 2026-12-19, Step 7. The owner exempted only [IOQS inventory authority](data_api_ssot.md) from the issue gate for Step 7 completion and entry into Step 8. This supersedes the blanket gate below for this dependency. A consistently filtered nonempty inventory could still cause deletion of valid articles. Confirm completeness with IOQS and compare against an authoritative inventory. Keep all deletion safeguards and carry this unresolved risk forward.

- 2026-12-19, Step 7, 9B. Added revision `071b7cb014c1` for local-only items and failure phases. Historical observations default to local_only=false and unknown failure phases stay null. Downgrade refuses to discard local-only history or recorded phases. Verified on disposable PostgreSQL with existing rows, invalid outcomes, a blocked downgrade, downgrade and re-upgrade, and Alembic check. The development database was not upgraded in this verification.

- 2026-12-19, Step 7, 9B. The owner confirmed local data is disposable. Revised eea54a68db7d and 826905648d0f in place for five article milestones and explicit job mode and phase. The [local PostgreSQL rebuild](local_postgres_reset.md) reached head and Alembic detected no new operations. Read-only SQL confirmed all three enums, required mode and phase, the full default on mode only, the plain_chunk_text seed and pgvector 0.8.7. No legacy article conversion or job backfill is needed locally. This exception does not apply to deployed databases.

- 2026-12-19, Step 7 and all subsequent steps. Long steps span multiple reviews. Record every finding in [open issues](current_step_issues.md) as it arises and remove it after verifying the fix. Keep open issues across checkpoints within the current step. Any open issue blocks completion and advancement. After completing the step, reset the file for the next step. Step 8 cannot begin while any Step 7 issue remains open.

- 2026-12-19, Steps 7–10. Replace the two-phase coordinator with synchronization, preparation, chunking and embedding passes. This enables local processing without embedding credentials and later vector generation from stored chunks. Only synchronization depends on IOQS inventory stability. Step 7 owns mode and phase persistence. Step 9 owns worker recovery. Pin registry identity and keep incomplete builds invisible. The ERD shows planned changes. No migration applied.

- 2026-12-19, Steps 7–8 and 15–16. PostgreSQL owns embedding configuration so indexing and retrieval can select compatible vectors across migrations. Plan a unique nullable configuration key and a separate prefixed-input row because the existing composite constraint cannot identify a named configuration and the historical seed describes plain text. Resolve once per indexing job, inject one client and close it on exit. Keep chunk size and overlap in settings. Step 8 covers migration and lifecycle checks. Diagnostics use registry metadata without OpenAI calls. No migration applied yet.

- 2026-12-19, Step 7 and all later checkpoints. Include realistic data-flow examples as inline comments in generated code so the reader can follow decisions and intermediate values while implementing each batch.

- 2026-12-20, Steps 21–22 (approved design, implementation pending). Supersedes the December 19 full HTML and passage-role proposals. To reduce output cost and protect source text, send the title and numbered sanitized blocks to DeepInfra for a [heading plan](spec.md#agent-input-and-output). Python adds a missing `h1`, replaces only an exact duplicate IOQS `h1` or preserves a distinct one. Insert supported `h2` titles or promote existing wording. Defer nested generation and body restructuring. Track editorial provenance, enforce [exact text preservation](spec.md#verbatim-preservation-and-publication), reuse validated results and fall back after at most one retry. Keep Step 7 unchanged. After Step 20B, compare the 20-article sample against deterministic retrieval before enabling by default.

- 2026-12-19, Steps 9, 13, 17 and all future HTML pages. Start with a [complete static UI](spec.md#html-pages-and-feature-ownership) so the user can copy the styled markup once. Review the copied template before the user adds data bindings, HTMX and Alpine.js in later checkpoints. This changes handoff order only.

- 2026-12-19, post-deployment order. Preserve Steps 13–14 and early IOQS access at 14B. Remove the retrieval improvement pair without a placeholder. After Step 20B, deliver AI formatting (21–22) and scheduling (27–28). The numbering gap is intentional. Use read-only job checks on request, including initial scheduled runs. This order supersedes earlier numbering.

- 2026-12-19, Steps 9–10, 27–28 and later resource milestones. Adopt [three independent background tasks](spec.md#61-scheduling-jobs-and-recovery) for articles, tags and verse explanations. Each run covers one resource so progress, retries and failures remain independent. This supersedes the mixed-job plan while retaining defensive storage tests. Build articles first and reuse the workflow behind each later task.

- 2026-12-19, Step 7 onward. Apply [resource reuse guidelines](spec.md#preparing-for-reuse-across-content-resources) during implementation and review to reduce rework for tags and verse explanations. Separate processing from article-specific policy now, including Steps 21–22 formatting. Extract shared modules after verifying the next API. Article delivery scope and step order are unchanged.


- 2026-12-19, Steps 21–22. Supersede the earlier passage-role approach with [HTML formatting before extraction](spec.md#optional-agent-based-html-formatting). Give the agent fully sanitized HTML so it can use formatting cues before removing them. Validate verbatim content and publish the selected HTML in `articles.cleaned_html` with its matching generation so citations and indexed text agree. Preserve raw HTML and deterministic fallback. Step 7 remains unchanged.

- 2026-12-19, Steps 21–22. Adopt the [target article HTML structure](spec.md#target-article-html-structure) to clarify section boundaries for chunking and citations. Use one article title, sibling section headings and paragraphs. Validate agent-proposed roles before rendering and test text preservation against the deterministic baseline. Step 7 remains unchanged.

- 2026-12-18, Steps 7 and 21–22. The [20-article audit](chunking_experiment.md#cleaning-and-passage-extraction-audit) found accurate readable offsets but limited section context. Continue Step 7 with the current cleaner, extractor and 640/64 defaults. Defer structural enrichment to the final implementation and testing pair so its value can be measured against real retrieval results. Reuse validated metadata per article version and processing configuration.

- 2026-12-18, Step 7, Checkpoint 8A. Approved 640/64 as the initial article token limit and target overlap. The [20-article simulation](chunking_experiment.md) reduced oversized passages from 12 to 2 and total input tokens by 7.4% versus 512/64. Apply the settings manually, verify them in Step 8 and record baseline retrieval results in Step 20.

- 2026-12-18, Steps 7 and 13–14. Share deterministic embedding input construction so editors can inspect all chunk fields without embedding costs or extra storage. Compare readable and prefixed text for mirrored articles and optionally titled drafts. Test field parity, offsets and token budgets. Reconstructed inputs reflect current rules.

- 2026-12-18, Steps 9–20B. Supersedes earlier numbering through deployment. Both modes move into worker delivery and tests. Steps 11–12 populate and verify the mirror before diagnostics in Steps 13–14. Step 14B gives IOQS editors protected access immediately after validation. Later numbered steps shift by four, with separate MCP access in Step 20 and deployment in Step 20B.


- 2026-12-18, Steps 8A–10. Move inline orchestration and mode selection ahead of diagnostics so Step 8B can inspect real mirrored articles without embedding costs. Verify direct full runs and repeated sync-only runs followed by a full run. Step 8A requires evidence of a populated local mirror. Steps 9–10 reuse both modes for queueing and recovery.

- 2026-12-23, Step 9 dashboard. At the user's request, login and the entire admin dashboard now use English and left-to-right navigation. Labels follow database terminology for easier inspection. Arabic article data remains right-to-left. This supersedes the earlier RTL shell decision and applies to future dashboard diagnostics without changing ingestion or public citations.
- 2026-12-18, Steps 8B and 13–14. Use shared Jinja2 document and page wrappers for consistent RTL layouts while each feature owns its pages and fragments. Use Tailwind CSS, daisyUI, Alpine.js and HTMX. Wrappers created in advance. Step 8B wires assets and rendering for the first feature pages.

- 2026-12-18, Step 8B. Add repeatable local and production validation after Step 8 and before worker integration in Step 9. Check real mirrored HTML for extraction errors and silent text or citation defects. IOQS editors continue updating articles after deployment. Support corpus validation, lookup by upstream ID and private paste-and-preview of unpublished HTML using one read-only flow. Show editors the complete processing flow, technical diagnostics and suggested fixes so they can investigate both pasted drafts and existing articles by upstream ID directly. Verify protected production access in Step 16B. Record corpus coverage separately from deterministic test results.

- 2026-12-18, Steps 7–8. Use BeautifulSoup with lxml for classification and passage extraction after nh3 sanitization. Adopt LangChain Documents, splitters and the OpenAI integration incrementally to share a passage representation across processing stages. Retain application-owned persistence and lifecycle checks. Step 8 verifies metadata and token limits across these boundaries.

- 2026-12-16, Steps 7–10. Finish synchronization before indexing so embedding latency cannot extend IOQS pagination. Share one job ID. Inventory completion now marks the planned phase boundary. Step 7 starts with `index_pending_articles()` and Step 8 tests the coordinator. Steps 9–10 wire and verify orchestration, terminal status and phase-aware recovery. This supersedes the Step 5 combined inventory and job completion behavior for two-phase ingestion.

- 2026-12-16, Steps 5–6 and 9–10. Treat zero-total IOQS responses as upstream failures to prevent accidental deletion of the entire mirror. Client validation rejects them before any checkpoint. Finalization also requires a committed article action. Worker recovery must preserve both checks. Failed scans publish no missing records and allow a fresh scan. `.venv/bin/python -m pytest -q` passed 54 tests and 4 subtests in 56.79s with two existing SQLModel warnings. Verified preservation of indexed content, retry, and deletion after nonempty scans.

- 2026-12-16, future tag and verse explanation ingestion. Defer [shared scanner extraction](spec.md#shared-scanning-for-later-resources) until the second API is understood so its actual guarantees guide reuse. Adapt and regression-test articles first, then add each resource handler. Step 7 remains unchanged.

- 2026-12-16, Steps 5–6, 9–10 and 13–14. The user requested automatic deletion to remove the manual review step. This supersedes earlier review decisions. Finalization now deletes missing articles and their derived content after full validation and locked snapshot checks. Recovery must preserve those checks. Reports keep the Missing section as history, with no deletion action. Prior reports are never replayed for deletion. The original empty-inventory behavior was superseded by the safeguard above. IOQS coverage remains unverified. Verification with `.venv/bin/python -m pytest -q` passed 51 tests and 4 subtests in 59.84s with two existing SQLModel warnings. Disposable Compose PostgreSQL covered cleanup, empty inventories, replay, reappearance, timeout and atomic rollback on snapshot conflict.

- 2026-12-16, Steps 15B–17. Test the local MCP server with the team through a named Cloudflare Tunnel before provisioning EC2. After Step 16, deploy with GitHub and Compose using runtime variables and Cloudflare Flexible SSL subject to the origin security checks in the spec. Transfer verified PostgreSQL data once to reuse existing embeddings and avoid a second initial scan. Preserve production data across releases and begin scheduling after cutover.

- 2026-12-16, Step 7 and later manual implementations. Deliver one focused batch at a time. Wait for the user to apply it, review the actual changes, then generate the next batch so edits made during implementation propagate to later code. Review the final batch before paired testing.

- 2026-12-16, Step 7 and later implementation steps. The user prefers to build each feature in execution order so the purpose of each helper is clear when introduced. Start with the entry point and a few TODOs, then complete each branch down to its leaves before moving to the next TODO. Step scope and testing order stay unchanged.

- 2026-12-15, Step 5. The user authorized direct implementation to finish the existing working tree against the revised ERD. The inline service serializes article scan admission and deletion review. Reopening a job returns its saved report. Step 6 awaits confirmation, and Step 9 owns recovery of interrupted jobs.

- 2026-12-15, Steps 5–6 and later resource milestones. Keep `source_type` on both jobs and items so a future job can contain several resources with overlapping IDs. Use historical `source_id`, shared `mirror_action` and the item key `(job_id, source_type, upstream_id)`. Step 6 verifies isolation across types. Mixed execution will require per-resource checkpoints, coverage and leases.

- 2026-12-15, Steps 5–6, 9–10 and 13–14. Durable history moved to Step 5 because each page must commit its mirror changes, report items and checkpoint atomically from the first scan. Step 6 verifies failure isolation, replay, reconstruction, historical titles and latest-inventory deletion eligibility. Step 9 reuses the tables for leases, Dramatiq, Redis, recovery and the manual trigger. Step 10 tests worker recovery. Steps 13–14 render and test all nine report sections from persisted history. This supersedes the earlier persistence schedule.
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
