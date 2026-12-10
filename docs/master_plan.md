# Articles RAG Master Plan

Deliver article context retrieval from IOQS ingestion through a tested FastAPI endpoint and a stateless MCP tool callable from ChatGPT. Add scheduled ingestion after the MCP milestone. [The project specification](spec.md) governs behavior. Use the [IOQS API observations](data_api_ssot.md) for endpoint samples and pagination details. Tags and verse explanations stay outside this plan. ChatGPT owns the conversation and answer generation. Application-managed answering, Rules retrieval, canonical verse lookup, and conversation persistence are outside this article-context milestone.

## How to work through the plan

- Follow the numbered steps in order. Each odd step adds a feature. The following even step tests that feature before the next implementation step begins.
- **Implementation steps.** Recheck the repository and any relevant `CODEBASE_MAP.json` entries. Generate the implementation code in the chat, in dependency order, with each target path and its exact contents or edits. Do not write implementation code into the repository. The user types or applies the code and tells the assistant when it is ready for testing.
- **Testing steps.** Add test code and test-only fixtures directly to the project. Run the new checks and relevant existing tests. Report what passed, failed, or could not be verified. If an application change is needed, provide the fix in chat for the user to apply, then rerun the tests before continuing.
- Use Python's built-in `venv` for local Python tools and tests and Docker Compose for integration checks against real services. Use deterministic substitutes for IOQS and OpenAI embeddings in repeatable tests. Run external smoke checks separately when the required credentials or access are available.
- The paths and order below describe proposed modules. Reuse appropriate files already in place when a step begins. For each implementation handoff, list dependencies before their consumers, including configuration before clients, models before repositories, services before routes or tools, and entry points after the components they wire together. Keep feature-specific code together under `src/`.
- Follow the repository map workflow from the spec. If a map exists and a manual change affects it, include the proposed map edit in the handoff and verify it during the test step. Initialize the map only if requested.

## Phase 1 — Runtime and article storage

### 1. Implement the project runtime

**Code handoff order:** dependency declarations and environment template → shared settings and existing diagnostic integration → FastAPI application entry point and health route → container build and Docker Compose configuration.

Start a minimal application with the PostgreSQL/pgvector and Redis services. Separate development and production settings. Keep API keys and connection secrets outside committed configuration. Set up local development with `python -m venv .venv`. Keep the health route independent of RAG business logic.

### 2. Test the project runtime

Add startup, health route, and settings tests. Verify the local environment can import the app, Docker Compose configuration resolves in both environments, and the app and dependencies start in a disposable Compose environment. Confirm developer diagnostics are silent by default.

### 3. Implement async persistence and the article schema

**Code handoff order:** async database settings and session lifecycle → article mirror and cleaned document models → chunk and generation models → embedding model registry and vector models → Alembic configuration and revisions → repositories and registry configuration.

Use PostgreSQL with the `vector` extension and async SQLModel sessions. Define separate local and upstream article identities, one cleaned document per article, generation tracking, and the `document_chunks`, `embedding_models`, and `chunk_embeddings` relationships and constraints. Choose the PostgreSQL storage and search approach after checking compatibility with the registered OpenAI `text-embedding-3-large` configuration at 3,072 dimensions. Keep that choice testable on the deployed pgvector version.

### 4. Test migrations and storage

Add PostgreSQL integration tests for migrations on a fresh database, async sessions, vector insert and search at 3,072 dimensions, and registry and source uniqueness. Verify a chunk can have vectors from two separate model configurations and that a query selects only the intended configuration. Check clean document, chunk generation, and historical metadata relationships.

## Phase 2 — IOQS article ingestion

### 5. Implement the IOQS client and article mirroring

**Code handoff order:** upstream response schemas and client settings → HTTP client and path paginator → article lifecycle and update classification → mirror service using the article repository.

Build the HTTPS requests using `{limit}/{page}` in the path. Validate pages and track full inventory coverage. Mirror upstream records, stamp `last_ingestion_time` on local writes, and apply the specified comparison with upstream `updated_at`. Apply explicit soft deletes and track missing IDs for manual review after a successful full scan. Implement hard deletion through the reviewed path and enforce the stale update and restoration rules. Ignore `enabled` for eligibility.

### 6. Test the IOQS client and mirroring

Add HTTP fixture and database tests for paginated responses, repeated or mismatched pages, inserts, qualifying updates, unchanged records, precise timestamps, and restart-safe repeated writes. Cover explicit soft deletion, stale updates, partial scans, and the requirement for review before hard deletion. Document the accepted timestamp cutoff behavior with a test. If upstream access is available, smoke test one small live page separately.

### 7. Implement cleaning, chunking, and indexing

**Code handoff order:** HTML cleaning and content classification → readable passage and tokenizer utilities → OpenAI embedding adapter → chunk and generation persistence operations → article indexing service.

Store cleaned full HTML separately, sanitize it for rendering, and preserve readable Arabic passage text and locations. Keep placeholders in the mirror without embeddings. Enforce token limits including prefixes. Use bounded embedding batches. On a qualifying rebuild, persist pending indexing state with the mirror write, remove old chunks before generating replacements, and publish only complete compatible results. Gate writes on current source identity, version, and lifecycle. Keep failed and pending builds retryable independently of the timestamp cutoff.

### 8. Test cleaning, chunking, and indexing

Add fixture-based tests for RTL HTML, unsafe markup, placeholders, long passages, token limits, section boundaries, and embedding batching and dimension failures. Verify replacement order, generation completeness, stale result rejection, safe retry after partial failure, visibility during rebuild, and retained citation metadata.

## Phase 3 — Background processing and operations

### 9. Implement durable jobs and the local trigger

**Code handoff order:** job and lease models and migration → job-state repository and lease operations → scan orchestration and recovery service → Redis/Dramatiq configuration and worker entry point → development-only enqueue route and Compose worker wiring.

Persist progress, counters, attempts, failed article IDs, and scan coverage. Use leases, bounded retries, idempotent processing, and terminal failure reporting. Keep the HTTP trigger local-only and enqueue through the same service that scheduled jobs will use. Ensure the local route returns without waiting for IOQS or embedding requests.

### 10. Test workers, recovery, and the local trigger

Add tests for enqueue behavior, job status and counters, duplicate delivery, overlapping scans, expired leases, durable resume, and retry after the mirror write. Verify failed builds are picked up independently of article timestamps and that production does not expose the manual route. Run a worker integration check using PostgreSQL and Redis.

## Phase 4 — Article context retrieval and FastAPI

### 11. Implement the stateless article retrieval service

**Code handoff order:** request and result schemas and validated retrieval settings → model-aware article queries → deterministic ranking and filtering → result and citation metadata assembly → retrieval service.

Accept the search query on each request. Search compatible vectors from complete generations of live articles. Bound candidate search and returned chunks, apply relevance and deduplication, and return the ranked list. Include chunk text and ID, local and IOQS article IDs, title, absolute article and chunk URLs, generation ID, chunk position or section, embedding configuration, and retrieval configuration version. Include rank and retrieval score for debugging and identify the score metric or ordering convention. Keep each request independent of prior requests.

### 12. Test article retrieval and traceability

Add tests for Arabic queries, deterministic ranking, compatible vectors, deleted and incomplete source exclusion, bounded results, deduplication, empty results, and metadata accuracy. Verify a returned chunk can be traced back to its article, generation, and embedding configuration. Run search against a PostgreSQL fixture corpus.

### 13. Implement the FastAPI retrieval and article citation endpoints

**Code handoff order:** HTTP request and response adapters → sanitized article and chunk read services → Jinja2 templates and HTMX, Tailwind CSS, and Alpine.js assets → article, chunk, and retrieval routers → application wiring.

Expose the context retrieval service for testing and serve the full sanitized article and a direct citation view for each chunk. Support RTL Arabic and direct links from ChatGPT, with clear status for removed or superseded passages. Keep the local endpoint for triggering ingestion separate.

### 14. Test the FastAPI endpoints

Add HTTP tests for results and metadata, input validation, empty results, and citation pages, including deleted sources and sanitized HTML. Run an integration check from the manual scan trigger through retrieval, then follow both returned URLs and verify the full article and the exact cited chunk. Check RTL rendering and unavailable historical chunks.

## Phase 5 — MCP context tool and ChatGPT

### 15. Implement the MCP context tool

**Code handoff order:** tool input and output adapters → feature tool registration → MCP server and connection access configuration → FastAPI mounting and lifecycle wiring → deployment configuration.

Expose one article context tool to ChatGPT. Accept a query and return the same ranked chunk list and metadata as FastAPI. Tool access and caller authentication follow the chosen connection setup. The tool stores no chat state and performs no answer generation. Keep ingestion operations outside its tool surface.

### 16. Test MCP and verify ChatGPT integration

Add tests for discovery, tool invocation, input validation, error handling, and payload parity with FastAPI. Use a real MCP client to retrieve context for an Arabic query and verify the provenance and both absolute citation links. When ChatGPT access is available, verify that ChatGPT can call the tool and use the returned passages to answer. Start evaluating retrieval quality once the tool is usable. Record representative Arabic queries, expected supporting passages, and misses so quality testing can continue while scheduled ingestion is built.

## Phase 6 — Post-MCP scheduled ingestion

### 17. Implement the production scan schedule

**Code handoff order:** scheduler settings → APScheduler registration and startup lifecycle → scheduler entry point → production Compose wiring.

Configure a single scheduling owner with an explicit timezone and interval. Use the existing enqueue operation, with database leases handling overlap and recovery.

### 18. Test scheduling

Add scheduler tests for registration, configured interval and timezone, startup behavior, and the shared enqueue path. Run a Compose smoke check that shows one schedule owner and one successful fixture-backed job through the worker.

## Phase 7 — Later retrieval quality improvements

### 19. Implement the selected retrieval improvement

**Code handoff order:** evaluation-approved retrieval settings → candidate selection or reranking component → integration with the existing retrieval service → diagnostic metadata.

Use the Arabic query set and baseline results collected during MCP testing. Select reranking or another technique based on observed retrieval misses. Keep article and chunk links stable and preserve the trace metadata as candidates are reordered or filtered.

### 20. Test the retrieval improvement

Add regression and evaluation tests. Compare the baseline and candidate on the same Arabic queries for relevance, latency, and resource cost. Check citation and metadata parity across FastAPI and MCP. Report trade-offs before making the improvement the default.

## Completion criteria

The MCP milestone is complete when the manual endpoint can trigger ingestion, FastAPI exposes the article context for testing, and ChatGPT can retrieve traceable chunks through the MCP tool. Verify scheduled ingestion separately after that milestone using the same ingestion service. Record test results and any external access blocker.
