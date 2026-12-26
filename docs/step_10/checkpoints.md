# Step 10 — Public search and private history

[Approved specification](step_10_spec.md) · [Progress](progress.md) · [Open issues](../current_step_issues.md)

**Preparation already covered.** The [shared embeddings move](../progress.md#step-10-preparation--2026-12-24) supplies the provider client, registry and vector operations. Keep question retrieval in `src/retrieval/` and citation pages in `src/articles/`. ChatGPT owns conversation and answering. MCP starts in Step 11.

Use one running example across checkpoints. For «ما الفرق بين منه وفيه؟», follow a passage from [IOQS article 64](../chunking_quality.md#implicit-headings) through search, JSON, dashboard and citation. Use deterministic fixtures for assertions. Record actual corpus results separately without assuming a particular rank.

### Optional playground checks between batches

Use [src/playground.py](../../src/playground.py) to call each production function as it becomes available. Keep experiments temporary and use `pr()` for concise results. With the [shell helpers](../../commands.md#shell-helpers) loaded and the development API running, use `dev exec api python -m src.playground` for read-only corpus inspection. Use the [disposable playground](../../commands.md#disposable-playground) for fixture writes and deletion scenarios. Start with synthetic vectors to avoid provider charges. Keep permanent assertions in pytest.

## Part A — Autonomous implementation

### 10A.1 Shared design and public screens

Start at `/`. Build the shared theme and [landing page](landing-responsive.png), then the static [results](results-responsive.png) and [reader](article-responsive.png) with representative Arabic content. Follow the [design and interaction requirements](step_10_spec.md#shared-design-and-access). Use static templates first. The approved designs allow this part to proceed without intermediate pauses.

**Pass when** — Build assets and check desktop, tablet and phone layouts. Replace the root redirect regression with anonymous and signed-in landing checks. Verify protected dashboard navigation, single-submission question handoff, long input, example states, full cards and one selected highlight. No live retrieval, provider calls or history writes.

### 10A.2 Private history storage and screens

Start from the protected list and detail views. Add the minimal [history schema](step_10_spec.md#private-retrieval-history) and migration, then connect the screens to disposable records. Keep automatic recording for Part B.

**Pass when** — Check migration upgrade, downgrade and drift. Verify authentication on pages and fragments, safe rendering, pagination, ordered IDs and scores, missing chunks, empty and failed requests, channel distinction and manual cleanup on disposable data. Review Part A before starting Part B.

## Part B — Approved batches

Pause after each batch. Preserve the approved public screens and follow new calls from entry point to dependencies.

### 10B.1 Live article and passage citations

Wire the approved reader to public article and chunk routes. Verify exact generation ownership, absolute URLs, complete sanitized HTML, direct article access, selected-only highlighting across markup, scroll targeting and reading controls. Test missing, deleted, mismatched and superseded evidence without exposing private diagnostics.

**Playground** — Open `/articles/64` for IOQS upstream ID 64. Verify that a different article with local ID 64 cannot be substituted. Inspect its local ID, active generation and one chunk’s ID, offsets and text excerpt. Generate both URLs and open them to compare the displayed passage with the stored text.

**Pass when** — Follow both links without cookies. Verify correct Arabic text, safe rendering and absolute URLs. Test mismatched identities, missing IDs, deleted articles and superseded generations, including a replacement with the same chunk index. Verify private article pages still require login.

### 10B.2 Stateless question search and ranking

**Entry point** — Call the retrieval service directly with one question. Review in two batches if needed, first the query embedding and eligible candidate search, then ranked selection.

- Validate the question and load one versioned retrieval configuration. Evaluate and record the result count, candidate and token limits. Reject invalid counts, booleans and excessive values. Configure all [five limits](../../commands.md#retrieval-settings) through the environment and tune the defaults after corpus evaluation.
- Embed plain query text using the shared client and resolved model configuration. Search PostgreSQL by exact model ID. Check article ownership, live status and active complete generation **before** limiting candidates. The [existing vector helper](../../src/embeddings/repositories/embeddings.py) alone only checks model compatibility.
- Bound candidate expansion, order ties deterministically, remove overlapping near-duplicates and apply relevance, diversity and context limits. Keep whole passages and allow distinct useful chunks from one article. Return fewer results or an empty list when appropriate.

**Playground** — Inspect the search in three small runs using the same question.

1. Check the plain query text, configuration version, model ID and vector dimensions. Omit the vector values.
2. Call the candidate query and inspect ordered chunk IDs, article IDs, generation IDs and distances before selection.
3. Compare those candidates with the final ranks and token total. Use overlapping fixture chunks and a small budget to see which passages survive.

**Pass when** — With mocked embeddings and disposable PostgreSQL, verify the query input, model and dimension checks, ranking, ties, repeated independent calls, overlap, multiple sources, budgets and no matches. Put nearer ineligible vectors ahead of valid ones to prove filtering precedes the limit. Cover inactive, incomplete, deleted and wrong-model rows. Verify invalid input makes no provider call and provider failure remains distinguishable from no matches.

### 10B.3 FastAPI question endpoint and evidence contract

**Entry point** — Submit one Arabic question to FastAPI. Validate the request, invoke 10B.2 once and attach the 10B.1 links using the named routes. Keep the [evidence contract](../spec.md#article-context-response-for-fastapi-and-mcp) reusable by the dashboard and future MCP tool.

Each ranked result includes full chunk text, rank, score and metric, article title, local and upstream IDs, generation ID, chunk ID and index, section, offsets, token count, embedding configuration, retrieval configuration version, `article_url` and `chunk_url`. Identify unavailable optional metadata explicitly.

Connect best-effort recording at the shared boundary. Test one record per request, including failures and empty results. Simulate storage failure and verify the original response and safe diagnostics.

**Playground** — Call the service with the same fixture and serialize the response model. Compare the first result’s rank, score, IDs and URLs with the HTTP response in Postman.

**Pass when** — Exercise the real HTTP route with controlled provider responses. Compare order, scores and metadata against the service and stored rows. Follow both URLs for each result and match the passage text and identity. Verify empty results, invalid or oversized questions, configuration errors, provider failures and safe error responses. No conversation state or generated answer is required.

### 10B.4 Live public search and acceptance

Connect the landing submission and `/search` to the same service. Replace fixture states with live results. Follow the [public results contract](step_10_spec.md#public-results). Keep questions out of URLs and protect diagnostic history.

**Playground** — Compare ordered IDs and scores with the API and public cards using identical fixtures.

**Pass when** — Verify anonymous search, no double submission, score and count accuracy, repeated articles, full Arabic text, errors, empty results and private recording. Check that each three-line preview expands independently with the mouse or keyboard. Follow the dedicated article link to the exact highlight. Return to the same draft, results, expanded cards and scroll position without another provider call or record. Verify search and citation links reveal no private history.

Before closing Step 10, inspect representative questions against the [indexed corpus](../chunking_quality.md) without re-ingesting or rebuilding vectors. Record observed relevance, misses, citation accuracy and chosen limits. Run the frontend build, full regression and applicable map checks. Record results in [Step 10 progress](progress.md) and update [project progress](../progress.md) only after all required checks pass and open issues are resolved.
