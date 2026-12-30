# Step 13 — Generalize the article flow

[Roadmap](../master_plan.md#active-roadmap) · [Shared boundaries](../spec.md#preparing-for-reuse-across-content-resources) · [Open issues](../current_step_issues.md)

Only articles are live in this step. Preserve committed data, indexing, retrieval, dashboard behavior, URLs, FastAPI contracts and the MCP tool name and input. The two intentional changes are the smaller MCP response and citations limited to evidence used. The [previous publication plan](../archive/steps_13_14.md) remains archived.

## 13.1 Establish the article baseline and handler

Start at [run_ingestion and execute_ingestion](../../src/ingestion/services/ingestion.py). Trace the five modes, worker dispatch and manual caller. Capture representative article fixtures and baseline outputs before extraction, including skipped, updated and deleted articles, ordered matches, UI states and exact links. Define the small handler and common input at the first point of use. Keep article mapping and storage in the article feature.

Check that the same fixtures pass through the article handler without changing phase order, transaction boundaries or model pins. Exercise an in-memory second resource with overlapping IDs.

## 13.2 Share synchronization and job control

Follow [synchronize_articles](../../src/articles/services/synchronization.py) through pagination, mirroring, checkpointing, reconciliation and reports. Move common orchestration into ingestion. Scope jobs, claims, recovery, resets and historical lookups by resource. Keep a single sequential worker.

Test partial scans, zero totals, replay, stale writes, soft deletion, restoration, validated hard deletion, manual repair and cancellation. Verify same-resource exclusion, different-resource queueing and isolation of records with equal IDs.

## 13.3 Share preparation, chunking and embedding

Follow the coordinator through [preparation](../../src/articles/services/preparation.py), [chunk processing](../../src/articles/services/chunk_processing.py) and [embedding](../../src/articles/services/embedding.py). Pass resource data and prefix rules into common operations. Keep the existing article title and section rules.

Compare sanitized HTML, passage offsets, chunk boundaries, embedding inputs, token counts and skipped rows with the baseline. Exercise interrupted builds, retries, stale publication, generation ownership and both index resets.

## 13.4 Share retrieval and simplify MCP

Start at [retrieve_articles](../../src/retrieval/services/context.py). Separate common evidence from the existing article API adapter and the [MCP projection](../../src/retrieval/routes/mcp.py). Prepare independent resource selection and one history entry per request. Preserve existing history and the article-only response contract for FastAPI.

Verify [retrieval requirements](../spec.md#multi-resource-retrieval) with deterministic scores, ties, empty and failed results. Assert the six MCP fields exactly, retain Arabic counts and test the used-passage citation instructions. Compare article API output, eligibility, ranking and history against the baseline.

## 13.5 Share dashboard and reader components

Start at [article details](../../src/articles/templates/screens/article_detail.html), then cover lists, job controls, diagnostics, search, history and [citations](../../src/articles/services/citations.py). Extract common sections and supply resource-specific labels and fields. Keep article-only controls and routes working without exposing future resources.

Check authenticated actions, CSRF, safe HTML, RTL layout, passage highlighting, old links and navigation. Run the complete regression suite and Compose integration checks. Review both maps and record results in [progress](../progress.md). Finish locally and include this work in the Step 14 release.
