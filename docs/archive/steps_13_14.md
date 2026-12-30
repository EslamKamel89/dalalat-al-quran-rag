# Archived Steps 13 and 14

Deferred on 2026-12-30 with no scheduled date. The numbers below refer to the previous [roadmap](../master_plan.md#active-roadmap).

## 13. Publish the app to the ChatGPT Store

Verify the production endpoint at `https://dalalat.rag-ai.org/mcp/` before submission. Keep direct MCP access available.

### 13.1 Submit for OpenAI review and public publication

Follow the [OpenAI submission guide](https://developers.openai.com/plugins/deploy/submission). Verify domain ownership, prepare the package, privacy disclosures, test cases and walkthrough, and keep the reviewed endpoint available. Address feedback and publish after approval. Record submission, approval and publication separately.

### 13.2 Share with the IOQS team and community after approval

Verify the published listing and an Arabic search from an eligible account outside the development workspace. Check that each [passage label](../spec.md#article-context-response-for-fastapi-and-mcp) opens its exact highlighted passage, including multiple links from one article. Share the listing link and example questions with the IOQS team and community. Record the link, date and feedback channel. Close Step 13 after all checks pass and open issues are resolved.

## 14. Enhance cleaning with an AI agent

Follow the [agent contract and examples](../spec.md#agent-input-and-output) after Step 7 classification and before passage extraction. Keep enhancement disabled by default. Skip placeholders. Check PostgreSQL for a compatible validated result before sending the IOQS title and complete numbered sanitized blocks to one DeepInfra model. Request only a strict JSON heading plan.

Have Python enforce the three main heading cases, insert generated section titles or promote existing headings and preserve all other structures. Track editorial provenance. Apply [verbatim verification and fallback](../spec.md#verbatim-preservation-and-publication) with at most one retry. Defer deeper heading generation and body restructuring.

Extract passages, offsets, chunks and embeddings from the selected HTML. Publish it atomically in `articles.cleaned_html` with the matching generation. Preserve raw HTML, IOQS title and historical citations. Support a controlled first pass, stale result rejection and rollback to deterministic indexing.

**Before closing.** Mock DeepInfra and reproduce the [input, plan](../spec.md#agent-input-and-output) and [rendered example](../spec.md#target-article-html-structure). Test absent, identical, different and multiple main headings, matching ordinary paragraphs, empty sections, introductions, promotion and insertion. Preserve existing nested headings, lists, tables and quotations. Reject malformed plans, invalid IDs, unsafe targets and markup. Verify provenance and fail on even a single unauthorized character change, including whitespace, punctuation, diacritics and Quranic symbols. Test omissions, duplication and reordering, including changes to promoted source headings.

Check disabled mode, placeholders, oversized inputs, timeouts, one retry, deterministic fallback and cache invalidation. Verify no calls on compatible reuse, chunking or embedding changes alone, synchronization, diagnostics or retrieval. Test stale and concurrent writes, unchanged source fields, atomic publication, offsets, token limits, historical citations and rollback. Run the full suite.

Repeat the [20-article audit](../chunking_experiment.md#cleaning-and-passage-extraction-audit) with enhancement off and on using the same Arabic questions from a [fresh baseline](../step_11/progress.md#step-14-baseline), retrieval settings and chunk budgets. Review generated claims and section boundaries manually. Record verbatim results, heading errors, passage continuity, retrieval relevance, citation precision, fallback rate, tokens, actual cost and latency. Require 100% verbatim preservation, zero unsupported claims in the reviewed sample and meaningful retrieval gains without compromising citations before recommending default enablement. Document the decision.
