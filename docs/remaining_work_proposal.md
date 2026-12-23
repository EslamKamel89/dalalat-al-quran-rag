# Archived proposal · 2026-12-23

**Superseded.** Use the [active roadmap](master_plan.md#active-roadmap) for execution. This earlier comparison uses the old numbering, hostnames and release order. It is retained only to explain which requirements were reconsidered.

## Recommendation

Finish manual repair and its safety tests first. Reuse the indexed local database for mirror verification and the existing dashboards for editorial work. Keep the current milestone numbers so historical links remain useful. The main change is to narrow what each milestone still needs to deliver.

| Milestone | Reuse | Remaining acceptance work |
|---|---|---|
| 9.12 → 9.13 | Protected actions, session CSRF, job detail and lifecycle handling | After the operator confirms worker termination, lock and recheck the named running article job. Honor pending cancellation, otherwise mark it failed. Preserve committed work and record timestamps. Never publish during repair. Verify API and dashboard behavior, then finish the runbook, maps and Step 9 review. |
| 10 | [Delivery tests](../src/ingestion/tests/worker/test_deliveries.py), [coordinator tests](../src/ingestion/tests/storage/test_coordinator.py), existing storage, authentication and dashboard suites | Match existing tests to Step 10 requirements first. Add missing repair, interruption, race, stale-write, migration and authorization cases. Exercise the worker with disposable PostgreSQL and Redis, verify all modes and terminal polling, then run the full regression. |
| 11 → 12 | Jobs 1 and 2 already exercised two real inventory scans, unchanged records and reuse of stored chunks. | Replace the fresh-mirror exercise with a verification pass on the existing corpus. Compare IDs, HTML and lifecycle data with IOQS. Record separate job histories and verify sync-only behavior as described below. |
| 13 → 14 | [Article list and detail](../src/articles/routes/dashboard.py), HTML previews, passage extraction, stored generations, vectors, input reconstruction and the [corpus audit](chunking_quality.md) | Add the missing read-only validation service, corpus summary, exact upstream-ID diagnostics, draft preview and phase-specific failure review. Reuse existing views. Compare JSON and HTML with production processing, including articles without stored chunks. Test access, safe error reporting, draft privacy and absence of writes or external calls. |
| 14B | Development port, named diagnostics hostname and operator login flow | Verify authenticated editorial access separately. Provide an editorial landing page and safe login return destination. Allow only the approved editorial paths, login, logout and assets. Test denial of jobs, ingestion and unrelated routes, including direct URLs. Record availability and shutdown. |
| 15 → 16 | Active article generations, stored vectors, model registry and embedding client | Implement and test stateless Arabic query retrieval, exact model compatibility, live-source filtering, bounded ranking, deduplication and traceable citation metadata. Measure retrieval using the existing corpus. |
| 17 → 18 | [Scan report calculations](../src/articles/services/scan_reports.py), private job evidence and sanitized article rendering | Deliver the context API and public article and exact-chunk citations, including removed and superseded states. Reuse the protected job detail for the nine report sections if it satisfies the report contract. Test historical accuracy, access boundaries and absolute links. |
| 19 → 20 | One retrieval service and the citation pages | Expose one stateless MCP tool. Verify FastAPI parity, a real MCP client, ChatGPT source links, Arabic queries and empty results. Restrict the separate MCP hostname to MCP and required citations. Save the query baseline for Step 22. |
| 20B | Verified local PostgreSQL corpus | Verify the release on EC2, transfer the database once and reconcile counts and citations. Preserve production data on later releases. |
| 21 → 22 | [Chunk quality cases](chunking_quality.md) and [heading examples](heading_only_chunks.md) | Evaluate optional heading enhancement with the same queries and budgets. Check verbatim preservation, fallback, citations and retrieval gains. Evaluate quotation overlap separately because formatting alone may leave it unchanged. |
| 27 → 28 | Existing admission, delivery recovery and monitoring | Add and test production scheduling last. Monitor only eligible unstarted queued deliveries. Keep abandoned running jobs and failed-job replacement under operator control. |

## Decisions that affect acceptance

### Preserve the indexed corpus during Steps 11–12

The two real runs used `chunk_only` and `full`. Neither demonstrates a standalone `sync_only` run. Retain two separately authorized sync-only runs on the existing mirror, recording IDs, coverage, source changes, article identities and vector counts before and after. Check that the runs produce no new embeddings. Use controlled fixtures to verify fresh articles remain pending and to exercise destructive lifecycle cases. Avoid a development reset or paid re-embedding solely to recreate the original sequence. Confirm IOQS inventory authority separately before relying on absence as evidence of deletion.

### Separate operator access from editorial access

The current root and successful login lead to the operator jobs page. IOQS reviewers need an allowed editorial destination before jobs are denied at the tunnel. Keep local operator access working. Verify anonymous denial and authorized editorial access through the actual public hostname before sharing it. Reserve `mcp.rag-ai.org` for Step 20.

### Reuse the report implementation where possible

Check the existing job detail against all nine required report sections, counts, complete title lists, partial runs and historical evidence. A filtered page of current items alone cannot satisfy that contract. Prefer a protected report view sharing existing queries and templates if separate navigation is required. Public citations must work independently of administrator sessions.

Approval of this proposal would change future scope only. Record any approved changes in the master plan and tracker before applying them. Retain the full acceptance requirements in the [specification](spec.md).
