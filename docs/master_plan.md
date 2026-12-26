# Articles RAG Master Plan

## Active roadmap

| Step | Deliverable | Completion evidence |
|---|---|---|
| 9 | Manual repair and ingestion closeout | Safe repair and all worker and dashboard checks pass. |
| 10 | Public search, question API and private history | Search and API agree on ranked passages. Only operators can inspect history. |
| 11 | [MCP server and private ChatGPT integration](step_11/checkpoints.md) | [Complete · 2026-12-26](step_11/progress.md#private-testing) |
| 12 | [AWS EC2 release](#12-prepare-production-and-deploy-to-aws-ec2) | Verify production data, access, direct MCP and passage citations at the permanent hostname. |
| 13 | [ChatGPT Store publication](step_13/checkpoints.md) | Publish after approval, verify the listing and share it with IOQS and the community. |
| 14 | [AI-assisted HTML cleaning](#14-enhance-cleaning-with-an-ai-agent) | Verify source fidelity, fallback and retrieval quality against a fresh enhancement-off baseline. |

Testing is mandatory inside every step. [Steps 1–8](#completed-history) and accepted [Step 9 checkpoints](step_09/progress.md) retain their original numbering. The [specification](spec.md) defines behavior and [progress](progress.md) records evidence.

### 9. Implement background execution, recovery and the manual trigger

Keep the accepted admission, dispatch, worker, coordinator and dashboard work. Complete [9.12 and 9.13](step_09/checkpoints.md#912-manual-repair-of-an-abandoned-job). Confirm worker termination before locking and rechecking the named running article job. Honor pending cancellation, otherwise mark it failed. Preserve committed data and history. Repair never publishes. Restart the worker before a separate operator-confirmed replacement.

**Before advancing.** Verify repair from Postman and the dashboard, including unauthorized, stale and repeated requests. Complete the [worker and dashboard checks](step_09/checkpoints.md#step-9-acceptance-checks), run the full regression and finish the operating instructions. Reuse the [real ingestion evidence](progress.md#development-verification-2026-12-23) and test destructive scenarios on disposable data.

### 10. Public search, question API and private history

Follow the [approved Step 10 specification](step_10/step_10_spec.md) and [checkpoints](step_10/checkpoints.md). Shared embeddings preparation is recorded in [progress](progress.md).

1. **Autonomous Part A.** Build the shared purple theme, public landing page, static Arabic search and reader screens, history migration and working private diagnostic screens with disposable records.
2. **Reviewed Part B.** Connect citations, stateless ranked retrieval, question API, minimal diagnostic recording and public search in approved batches.

**Before advancing.** Verify API and public result parity, exact passage links, deterministic bounds and failure handling. Confirm private history access, best-effort recording and manual cleanup. Evaluate limits on the indexed corpus and record full regression results.

### 11. Stateless MCP server and ChatGPT connection

[Checkpoints](step_11/checkpoints.md) · [Progress](step_11/progress.md)

**Complete · 2026-12-26.** Private integration completes Step 11. The next step is [AWS EC2 release](#12-prepare-production-and-deploy-to-aws-ec2).

#### 1. Establish a permanent public hostname

Route `https://dalalat.rag-ai.org` through the existing Cloudflare Tunnel. Set `APP_PUBLIC_ORIGIN` to that origin so MCP and absolute citations retain the same public URLs when the backend moves to EC2.

#### 2. Complete the MCP server

Mount one article context tool in FastAPI. Adapt the Step 10 service to MCP, preserving rank, metadata and citation URLs. ChatGPT owns conversation and answering. Exclude management operations and conversation storage.

Implement [semantic reranking by ChatGPT](spec.md#semantic-reranking-by-chatgpt) in the tool instructions. Ask ChatGPT to prioritize direct evidence across all returned passages while preserving the full citation list. Keep the backend ranking unchanged.

**Server checks.** Test discovery and invocation with a real MCP client, input validation, independent requests, empty results, errors and response parity with FastAPI. Inspect the instructions exposed through discovery for lower-ranked direct evidence, insufficient evidence and complete citations. Verify the tool exposes no administrative actions. Check that each tool invocation records the submitted question and ordered IDs and scores once under the MCP channel.

#### 3. Register a custom MCP server

Verify anonymous access to `/mcp/` and citations, dashboard session protection, management authorization and CSRF through the tunnel. In ChatGPT, choose **Add custom MCP server** with `https://dalalat.rag-ai.org/mcp/` and no authentication. Confirm discovery and one Arabic invocation.

#### 4. Test privately through ChatGPT

**Before advancing.** From ChatGPT, verify discovery, Arabic retrieval, multiple articles, multiple chunks per article and empty results. Replay [the article 64 question](step_10/progress.md#corpus-evaluation) «ما الفرق بين منه وفيه؟». Record the returned order and check whether ChatGPT uses the direct explanation even when another passage scores higher. If the order has changed, include another case with direct evidence below rank one. Verify that insufficient evidence is acknowledged and all returned sources remain linked. Follow each source link to its exact highlighted passage and check the reader’s link to the original article. Verify anonymous denial of private pages and unauthorized mutations. See the [operator acceptance and evidence gaps](step_11/progress.md#private-testing). Capture the comparison dataset in Step 14 before enabling enhancement.

### 12. Prepare production and deploy to AWS EC2

Follow the [Step 12 checkpoints](step_12/checkpoints.md) and record verified commands and rollback procedures in the [deployment guide](deployment.md) without credentials. Build the release from the tested revision, check the frontend build and smoke-test CSS, JS and fonts from the image. Follow the [deployment requirements](spec.md#deployment-and-data-transfer).

1. Size and provision a single Ubuntu EC2 instance with persistent storage. Restrict SSH to administrators, install Docker Compose and pull the tested public GitHub revision over HTTPS.
2. Inject production variables at Compose invocation from securely loaded shell values. Configure the production HTTPS base URL and Cloudflare proxy per [the deployment requirements](spec.md#deployment-and-data-transfer). Check origin reachability and host filtering. Route the production tunnel to `http://api:8000` inside Compose.
3. Start only PostgreSQL and a fresh Redis service. Match the local PostgreSQL 17 and pgvector versions. Prepare an empty target database and verify its identity before restoring.
4. Pause local ingestion, drain workers and confirm no active jobs remain. Verify the source contains only intended data. If fixtures are mixed in, prepare a clean copy and validate it first. Record source counts, Alembic revision, embedding configuration and a sample Arabic retrieval result.
5. Export a custom-format `pg_dump`. Transfer it over SCP, compare checksums and run `pg_restore` with error stopping and production ownership. Restore the schema before applying any outstanding Alembic migrations. Keep the source intact and retry failed restores in a fresh empty target.
6. Compare counts, revision, vector dimensions, generation completeness and sample retrieval with the source at the same revision. After restore verification and migrations, run `python -m src.core.seeders.system` before starting services. Repeat after upgrades on later releases. Start the production API and worker, then verify health, MCP discovery and invocation, production citation URLs and denial of development routes. Verify encrypted origin transport, authenticated dashboard access and anonymous denial on private routes. Confirm no re-embedding was needed.
7. Secure or remove temporary archives after verification. Document backups, restore rehearsal, rollback and routine releases using Git, Alembic and Compose. Preserve the production volume. Record cutover results before closing Step 12.

**Before closing.** Switch the backend behind the permanent hostname to EC2. Verify the private ChatGPT connection at the unchanged MCP URL. Public submission follows in Step 13. Check Arabic answers and citations on desktop and mobile after cutover. Repeat the Step 11 questions, tool calls, access checks and citation navigation against the new host. Compare results with the verified release snapshot, check for development URLs and verify recovery from backup before declaring the release complete.

### 13. Publish the app to the ChatGPT Store

Use the production endpoint verified in Step 12. Keep direct MCP access available.

- [13.1 Submit for OpenAI review and public publication](step_13/checkpoints.md#131-submit-for-openai-review-and-public-publication). Record submission, approval and publication separately.
- [13.2 Share with the IOQS team and community after approval](step_13/checkpoints.md#132-share-with-the-ioqs-team-and-community-after-approval). Verify the public listing and an Arabic search from outside the development workspace before sharing.

### 14. Enhance cleaning with an AI agent

Follow the [agent contract and examples](spec.md#agent-input-and-output) after Step 7 classification and before passage extraction. Keep enhancement disabled by default. Skip placeholders. Check PostgreSQL for a compatible validated result before sending the IOQS title and complete numbered sanitized blocks to one DeepInfra model. Request only a strict JSON heading plan.

Have Python enforce the three main heading cases, insert generated section titles or promote existing headings and preserve all other structures. Track editorial provenance. Apply [verbatim verification and fallback](spec.md#verbatim-preservation-and-publication) with at most one retry. Defer deeper heading generation and body restructuring.

Extract passages, offsets, chunks and embeddings from the selected HTML. Publish it atomically in `articles.cleaned_html` with the matching generation. Preserve raw HTML, IOQS title and historical citations. Support a controlled first pass, stale result rejection and rollback to deterministic indexing.

**Before closing.** Mock DeepInfra and reproduce the [input, plan](spec.md#agent-input-and-output) and [rendered example](spec.md#target-article-html-structure). Test absent, identical, different and multiple main headings, matching ordinary paragraphs, empty sections, introductions, promotion and insertion. Preserve existing nested headings, lists, tables and quotations. Reject malformed plans, invalid IDs, unsafe targets and markup. Verify provenance and fail on even a single unauthorized character change, including whitespace, punctuation, diacritics and Quranic symbols. Test omissions, duplication and reordering, including changes to promoted source headings.

Check disabled mode, placeholders, oversized inputs, timeouts, one retry, deterministic fallback and cache invalidation. Verify no calls on compatible reuse, chunking or embedding changes alone, synchronization, diagnostics or retrieval. Test stale and concurrent writes, unchanged source fields, atomic publication, offsets, token limits, historical citations and rollback. Run the full suite.

Repeat the [20-article audit](chunking_experiment.md#cleaning-and-passage-extraction-audit) with enhancement off and on using the same Arabic questions from a [fresh baseline](step_11/progress.md#step-14-baseline), retrieval settings and chunk budgets. Review generated claims and section boundaries manually. Record verbatim results, heading errors, passage continuity, retrieval relevance, citation precision, fallback rate, tokens, actual cost and latency. Require 100% verbatim preservation, zero unsupported claims in the reviewed sample and meaningful retrieval gains without compromising citations before recommending default enablement. Document the decision.

## Deferred scope

Separate editorial validation and draft-preview tools, a standalone nine-section ingestion report, production scheduling and periodic recovery monitoring remain deferred. Keep existing dashboards and manual ingestion available. Tags, verse explanations, Rules retrieval and application-managed answers remain outside this article release.

## How to work through the plan

- Review [open issues](current_step_issues.md) before every step and checkpoint. Record each finding as it arises, including its impact and how to verify the fix. Remove the entry once the fix is verified. Open issues block step completion and entry into the next step. Unverified IOQS inventory authority alone is exempt for Step 7 and remains documented in the API observations. After completing each step, reset the file to its heading and instructions.

- **Every step includes testing.** List every feature and its acceptance checks before implementation. Run focused checks during each checkpoint. Before advancing, verify all features, failure paths, access controls, integrations and regressions applicable to the step. Reuse existing coverage and add missing tests. Record results in [progress](progress.md). A failed or unverified required check keeps the step open.
- Guide ChatGPT connection and EC2 deployment in manual batches. Provide exact commands and expected results, then review redacted output and file changes before continuing.
- Follow the [checkpoint workflow](../AGENTS.md#checkpoint-workflow). The main discussion defines scope and the index baseline, independently reviews returned work, updates documentation and stages accepted changes on request.
- The temporary discussion checks relevant `CODEBASE_MAP.json` entries and implements one checkpoint directly in the shared checkout. Pause after each focused batch for user review. Inspect edits and callers before continuing, adapt to the user's choices and handle corrections the same way. Leave all changes unstaged.
- The main discussion adds requested permanent tests, reviews the complete implementation and reruns affected checks after corrections. Commit only on explicit request.
- Use Python's built-in `venv` for local Python tools and tests and Docker Compose for integration checks against real services. Use deterministic substitutes for IOQS and OpenAI embeddings in repeatable tests. Run external smoke checks separately when the required credentials or access are available.
- Reuse existing modules where appropriate and keep feature-specific code together under `src/`. Steps 1–8 retain their original handoff order for historical reference.
- From Step 7 onward, apply the [resource reuse guidelines](spec.md#preparing-for-reuse-across-content-resources) in each implementation batch and review. Identify which operations can work unchanged for tags and verse explanations. Keep article assumptions in the caller or a small resource-specific helper. Check that shared logic can be exercised independently of the article database and API.
- Except for the approved autonomous Step 10 Part A review sequence, follow the [static UI checkpoint and review](spec.md#html-pages-and-feature-ownership) first. Write the styled template directly and wait for review before integrating it from the entry point within the same checkpoint.
- Include explanatory comments directly in the code at each checkpoint. Use realistic fictional values to follow data through a loop, branch or function call. Explain why the decision matters and show what changes. Label assumed measurements and check arithmetic, units and boundaries. Keep useful examples when resolving temporary TODOs.

  Example comment above the passage assembly loop in `_group_ranges()`:

  ```python
  # Example with limit=640 and illustrative counts including the title and section.
  # The first passage already fits (280 tokens), so start with group[1:].
  # Adding the second brings the input to 510 tokens. The third would make it 690.
  # Yield the first two passages, then try to fit overlap before the third.
  ```
- For each implementation from Step 7 onward, show the entry point first. Explain what calls it and give a short example. Sketch its control flow with a few numbered `TODO` comments in execution order.
- Replace the first `TODO` with its code. When it calls a new helper, implement that helper next and follow its calls down to the smallest operations before returning to the next `TODO`. Introduce imports, settings, models and dependencies where first needed. Identify each edit in the reading guide.
- Finish by showing the completed entry point with all temporary TODOs resolved. Flag any prerequisites that must be in place before running the feature.
- Follow the repository map workflow from the spec. If a map exists and a change affects it, update the map directly and verify it before closing the step. Initialize the map only if requested.

## Completed history

The original implementation and testing pairs below are historical records. Earlier future-step references use the numbering in effect when those steps were accepted.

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

**Implementation order** — Start at the [four-phase coordinator](spec.md#four-phase-article-ingestion). Finish synchronization, prepare all eligible articles, persist chunks across the inventory, then embed stored chunks. Reuse the existing cleaner, extractor and chunker.

Follow [registry selection and lifecycle](spec.md#43-database-driven-embedding-configuration). Pin the registry ID for chunking and embedding. Open a shared client only for embedding batches. Use Alembic for the unique nullable configuration key. Run the system seeder separately after migration to install the historical and prefixed configurations. Thread the selected encoding, limits and input format through chunking and validation. Store vectors under the resolved ID. Close resources on every exit.

Step 7 owns mode and phase routing and reviewed migrations for job progress, CLEANED and CHUNKED milestones, failure phase, local-only items and generation snapshot and model identity. Use the revised initial migrations for the disposable local database and create standalone scans as sync_only. Preserve the standalone scan interface. Step 9 wires workers and recovery.

Store the full sanitized HTML in `articles.cleaned_html` and preserve readable Arabic passage text and locations. Keep placeholders in the mirror without embeddings. Share deterministic `build_embedding_input()` with diagnostics and keep the result transient. Use the [640/64 defaults](chunking_experiment.md). Count prefixes toward the 640-token limit and target 64 tokens of overlap within each section. Use bounded embedding batches. On restoration, rebuild sanitized HTML, chunks, and embeddings from the current indexable content. On each qualifying rebuild, persist pending indexing state with the mirror write, clear the old cleaned HTML, remove old chunks before generating replacements, and publish only complete compatible results. Gate writes on current source identity, version, and lifecycle. Keep unfinished builds retryable independently of the timestamp cutoff.

### 8. Test cleaning, chunking, and indexing

Test schema-only upgrade, downgrade and re-upgrade before seeding. Verify explicit system seeding twice, collision rollback, preservation of legacy rows and vectors, and refusal to drop populated configuration keys. Scope existing seed assertions by configuration. Verify selector uniqueness, invalid configuration rejection, one configuration resolution per relevant job and no embedding client during local phases, cleanup on failure and cancellation, tokenizer isolation, model limits and incompatible vector rejection.

Verify classification from sanitized text nodes, preservation of Arabic text and citation metadata through Document splitting, and token budgets including prefixes. Test the 640/64 defaults, configurable overrides, reduced overlap when space is limited and zero overlap across sections. Mock the embedding adapter for deterministic checks.

Verify all five mode plans, phase barriers, credential-free local processing, invisible partial generations, cross-article vector mapping and compatible embed-only replay. Verify phase gating, job and identity matching, empty work, bounded batches, cursor progress after failure, unchanged retries and item-level failure reporting. Verify synchronization can leave a running job ready for indexing. Use the [observed IOQS HTML patterns](data_api_ssot.md#article-html-samples) to build deterministic fixtures for adjacent Arabic spans, lists, Word-style markup and articles without explicit headings. Add fixture-based tests for RTL HTML, unsafe markup, placeholders, long passages, token limits, section boundaries, and embedding batching and dimension failures. Verify that restored articles become searchable only through a fresh complete generation and that pre-deletion work cannot be published. Verify replacement order, generation completeness, stale result rejection, safe retry after partial failure, visibility during rebuild, and retained citation metadata.
