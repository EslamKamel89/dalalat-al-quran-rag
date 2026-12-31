# Step 13 — Generalize the article flow

[Roadmap](../master_plan.md#active-roadmap) · [Shared boundaries](../spec.md#preparing-for-reuse-across-content-resources) · [Open issues](../current_step_issues.md)

Only articles are live in this step. Preserve committed data, indexing, retrieval, dashboard behavior, URLs, FastAPI contracts and the MCP tool name and input. The two intentional changes are the smaller MCP response and citations limited to evidence used. The [previous publication plan](../archive/steps_13_14.md) remains archived.

## 13.1 Establish the article baseline and handler

Start at the [manual enqueue route](../../src/ingestion/routes/articles.py). Trace admission, publication and the worker claim into [execute_ingestion](../../src/ingestion/services/ingestion.py) for all five modes. Capture representative article fixtures and baseline outputs before extraction, including skipped, updated and deleted articles, ordered matches, UI states and exact links. Define the small handler and common input at the first point of use. Keep article mapping and storage in the article feature.

Check that the same fixtures pass through the article handler without changing phase order, transaction boundaries or model pins. Exercise an in-memory second resource with overlapping IDs.

### Article regression baseline

The [manual route](../../src/ingestion/routes/articles.py) admits a queued job and publishes its ID after commit. The [article worker](../../src/ingestion/workers/worker.py) claims it and passes the saved mode to `execute_ingestion()`. The [test helper](../../src/ingestion/tests/helpers.py) starts one running job and calls the executor directly without Redis or a worker claim. Standalone scans also use `synchronize_articles()`.

The [coordinator tests](../../src/ingestion/tests/storage/test_coordinator.py) and [mode fixtures](../../src/articles/tests/ingestion/test_mode_integration.py) cover both entry paths and the phase barriers.

| Mode | Ordered phases | Model pin |
| --- | --- | --- |
| SYNC_ONLY | Synchronize | None |
| PREPARE_ONLY | Synchronize → Prepare | None |
| CHUNK_ONLY | Synchronize → Prepare → Chunk | Chunk |
| EMBED_ONLY | Embed from local chunks | Embed |
| FULL | Synchronize → Prepare → Chunk → Embed | Chunk, reused in Embed |

[Page mirroring](../../src/articles/services/mirroring.py) passes validated records through [ordered_inputs](../../src/ingestion/services/resources.py) and [ArticleHandler](../../src/articles/services/handler.py). The [common input](../../src/ingestion/schemas/resources.py) carries the upstream ID. Article storage supplies the separate local ID. Writes, observations and page advancement still commit together.

- In the split-mode fixture, placeholder article 18 becomes SKIPPED during preparation. Only 17 and 19 reach local embedding. In FULL, revising 17 and omitting 19 yields one update and one missing article. Soft deletion and restoration of 17 each count once.
- [Mirror fixtures](../../src/articles/tests/ingestion/test_mirroring.py) cover nullable timestamps and HTML, replacement of article metadata and a test-only second resource sharing IDs 817 and 818. The [shared scan tests](../../src/ingestion/tests/storage/test_resource_scans.py) extend that check to committed job history.
- [Search fixtures](../../src/retrieval/tests/storage/test_context.py) rank chunks 91 then 90 with scores 1 and 0.8. The first link is `http://test/articles/100/generations/73/chunks/91` and the second ends in `/90`. Both open highlighted passages. Invalid, empty and failed searches return 422, 200 with an Arabic empty state and 503 respectively. [Detail tests](../../src/articles/tests/dashboard/test_article_detail.py) cover tabs, navigation and protected access.

## 13.2 Share synchronization and job control

Follow [synchronize_articles](../../src/articles/services/synchronization.py) through pagination, mirroring, checkpointing, reconciliation and reports. Move common orchestration into ingestion. Scope jobs, claims, recovery, resets and historical lookups by resource. Keep a single sequential worker.

Test partial scans, zero totals, replay, stale writes, soft deletion, restoration, validated hard deletion, manual repair and cancellation. Verify same-resource exclusion, different-resource queueing and isolation of records with equal IDs.

### Shared scan and job boundaries

1. [Article operations](../../src/articles/services/synchronization.py) supply the handler, inventory, article writes and deletion policy. The client supplies validated pages. [Shared synchronization](../../src/ingestion/services/synchronization.py) accepts only a fresh job for that resource and checks cancellation before fetching and between committed pages.
2. [Page writes](../../src/ingestion/services/mirroring.py) preserve replay checks and ascending lock order. [Finalization](../../src/ingestion/services/reconciliation.py) requires nonempty coverage, rechecks cancellation and commits all missing snapshots with completion or advancement. Failed pages retain the previous checkpoint.
3. [Job locks](../../src/ingestion/repositories/jobs.py) isolate admission and reset by resource. Delivery, recovery, repair, cancellation and replacement all check the selected resource. Article routes keep their existing request bodies. The single worker still rejects unsupported deliveries before claiming.
4. [Report and history reads](../../src/ingestion/repositories/job_items.py) match both the job and item resource. Per-record history also matches both IDs. The [test-only resource](../../src/ingestion/tests/storage/test_resource_scans.py) shares IDs with articles and exercises complete and partial scans without enabling tag ingestion.

## 13.3 Share preparation, chunking and embedding

Follow the coordinator through [preparation](../../src/articles/services/preparation.py), [chunk processing](../../src/articles/services/chunk_processing.py) and [embedding](../../src/articles/services/embedding.py). Pass resource data and prefix rules into common operations. Keep the existing article title and section rules.

Compare sanitized HTML, passage offsets, chunk boundaries, embedding inputs, token counts and skipped rows with the baseline. Exercise interrupted builds, retries, stale publication, generation ownership and both index resets.

### Shared indexing boundaries

1. [Cleaning](../../src/ingestion/services/cleaning.py) takes a supplied sanitizer. Articles keep the allowlist, PENDING selection, snapshot checks and CLEANED or SKIPPED writes.
2. [Passages](../../src/ingestion/services/passages.py) carry offsets and optional source identity. Article indexing supplies the resource, local ID and upstream ID. [Chunking](../../src/ingestion/services/chunking.py) uses the [article prefix](../../src/articles/services/tokenization.py) for every trial and final input. Stored content and citation offsets exclude the prefix.
3. [Embedding](../../src/ingestion/services/embedding.py) checks cached vectors and uncached token counts. It checks cancellation before dispatch, then returns results in request order for article storage to recheck under lock. [Generation validation](../../src/ingestion/services/generations.py) checks every chunk against the source and the same rules before the article pointer can change.
4. The [chunk tests](../../src/articles/tests/ingestion/test_chunking.py) cover the saved corpus and a test-only second prefix with different heading rules. [Publication races](../../src/articles/tests/ingestion/test_vector_storage.py) include a foreign chunk with the same local ID. Only articles are enabled.

## 13.4 Share retrieval and simplify MCP

Start at [retrieve_articles](../../src/retrieval/services/context.py). Separate common evidence from the existing article API adapter and the [MCP projection](../../src/retrieval/routes/mcp.py). Prepare independent resource selection and one history entry per request. Preserve existing history and the article-only response contract for FastAPI.

Verify [retrieval requirements](../spec.md#multi-resource-retrieval) with deterministic scores, ties, empty and failed results. Assert the six MCP fields exactly, retain Arabic counts and test the used-passage citation instructions. Compare article API output, eligibility, ranking and history against the baseline.

### Shared retrieval boundaries

1. [retrieve_articles](../../src/retrieval/services/context.py) supplies the sole enabled resource to `retrieve_resources`. [ResourceSearch](../../src/retrieval/services/search.py) binds the lookup, citation builder and selection limits. Compatible searches share the trimmed question vector and pinned model. Each lookup opens a separate database session and starts its own ranking.
2. [Article eligibility](../../src/retrieval/repositories/candidates.py) retains the active generation, model, owner and deletion checks, with L2 distance then chunk ID ordering. [Selection](../../src/retrieval/services/selection.py) applies the resource’s similarity, overlap, per-source, result and token limits.
3. The [FastAPI adapter](../../src/retrieval/routes/articles.py) retains the 19 article fields. Public cards use shared evidence. [MCP](../../src/retrieval/routes/mcp.py) returns only `source_type`, `title`, `content`, `section`, `score` and `chunk_url` in each result, with the Arabic count or empty message. ChatGPT reviews all passages and cites only those used.
4. [History](../spec.md#history-storage-from-134) saves one private request after all lookups. The [second resource fixture](../../src/retrieval/tests/storage/test_resources.py) exercises equal local IDs, different budgets, failures and empty results. The [contract tests](../../src/retrieval/tests/storage/test_context.py) check discovery, payloads and highlights. Verify ChatGPT’s rendered labels separately during the combined release.

## 13.5 Share dashboard and reader components

Start at [article details](../../src/articles/templates/screens/article_detail.html), then cover lists, job controls, diagnostics, search, history and [citations](../../src/articles/routes/citations.py). Extract common sections and supply resource-specific labels and fields. Keep article-only controls and routes working without exposing future resources.

Check authenticated actions, CSRF, safe HTML, RTL layout, passage highlighting, old links and navigation. Run the complete regression suite and Compose integration checks. Review both maps and record results in [progress](../progress.md). Finish locally and include this work in the Step 14 release.

### Shared UI boundaries

1. The [article template module](../../src/articles/templates/components/resource.html) supplies labels, named routes and URL builders. The [article panel](../../src/articles/templates/partials/article_panel.html) supplies the enabled flag, series, parent and sequence. The dashboard owns the [list](../../src/dashboard/templates/components/resource_list.html), [header](../../src/dashboard/templates/components/resource_header.html) and [diagnostic tabs](../../src/dashboard/templates/components/resource_panel.html). Keep the resource key stable because it determines HTMX targets.
2. Jobs and Actions use the same [submission controls](../../src/ingestion/templates/components/job_submission.html) and [confirmation dialogs](../../src/ingestion/templates/components/confirmation.html). Bind endpoints in the feature template. Authentication, CSRF, typed resets and admission remain server checks. The [component tests](../../src/dashboard/tests/test_resource_components.py) supply fictional fields and paths without registering another resource.
3. Search supplies each [passage card](../../src/retrieval/templates/components/passage_card.html) with a link and label. History supplies each [saved ranking](../../src/retrieval/templates/components/saved_ranking.html) with its own matches, current passages and outcome.
4. Article routes verify ownership, deletion, generation and HTML before calling the [highlighter](../../src/public/services/citations.py). It checks exact offsets in normalized text and marks only matching text nodes. The [RTL reader](../../src/public/templates/layouts/reader.html) accepts sanitized markup and an optional verified original URL. The article screen supplies Arabic labels and preview examples. See the [link and highlighting tests](../../src/articles/tests/test_citations.py).
