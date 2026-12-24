# Step 10 progress

[Specification](step_10_spec.md) · [Checkpoints](checkpoints.md) · [Open issues](../current_step_issues.md)

2026-12-24 · [Shared embedding preparation](../progress.md#step-10-preparation--2026-12-24) verified. Design and scope approved. Step 10 is in progress.

| Checkpoint | Status | Evidence |
| --- | --- | --- |
| 10A.1 Public screens and shared theme | Implemented | Automated review passed. Visual review pending. |
| 10A.2 Private history storage and screens | Implemented | [Automated review passed](#main-review-of-part-a). Visual review pending. |
| 10B.1 Live citations | Pending | — |
| 10B.2 Search and ranking | Pending | — |
| 10B.3 API and recording | Pending | — |
| 10B.4 Public search and acceptance | Pending | — |

## 10A.1 verification · 2026-12-24

[Public routes](../../src/public/routes/pages.py) serve the landing page, illustrative search and article previews. A tab-local handoff keeps the question out of URLs. Results use fixed examples and the fragment selects one passage. The shared theme and local fonts are compiled through the [frontend build](../../commands.md#frontend-assets). No live retrieval, diagnostic persistence or corpus changes.

Full pytest passed 425 tests and 19 subtests in 90.77 seconds. The frontend build, 163 source map entries and ingestion map check passed. Temporary Node checks exercised long question handoff, replacement, restoration, validation and selected passage IDs. Rendered HTML checks covered both landing session states, dashboard protection and passage identity. Browser layout and actual interaction checks remain open.

## 10A.2 verification · 2026-12-24

[Retrieval history](../../src/retrieval/routes/history.py) adds a session-only list, boosted pagination and detail view. [Migration 499fe46250f3](../../migrations/versions/499fe46250f3_add_retrieval_history.py) keeps question, time, channel, outcome and ordered chunk IDs with scores. Current text is read separately. See [operation and cleanup](../../commands.md#private-retrieval-history-and-manual-cleanup).

Three focused PostgreSQL tests passed in 11.51 seconds. Verified session denial, HTMX expiry, pagination, safe rendering, current and missing chunks, saved order and manual deletion. Full regression passed 428 tests and 19 subtests in 93.58 seconds, including migration upgrade, downgrade, re-upgrade and schema drift. Frontend build, 171 code map entries and ingestion map check passed. Development data and schema were untouched. Visual review is pending. Review Part A before Part B. Recording begins in 10B.3.

## Main review of Part A

2026-12-24 · Reviewed the three approved responsive layouts and supplied logo against the public templates and assets. The search example now explains that smaller distances are closer, allows the question field to shrink on narrow screens and cancels the pending results timer when the visitor chooses an empty or failure example. A reader opened from search in a new tab with no prior entry uses the search link instead of an ineffective Back action.

The [public checks](../../src/public/tests/test_pages.py) cover repeated article titles, scores and reader links. The [Compose test](../../src/core/tests/runtime/test_compose.py) loads the packaged pages, scripts, stylesheet, images and Amiri font over HTTP, checks anonymous history denial and verifies the authenticated empty list. The [history suite](../../src/retrieval/tests/storage/test_history.py) also checks session storage outages, public preview isolation, invalid channel and outcome combinations, soft deletion and retired generations. PostgreSQL checks the matches array and its consistency with the outcome. The ordered item shape is declared in SavedMatch. Automatic recording remains outside Part A.

Full regression passed 430 tests and 19 subtests in 92.92 seconds, including disposable migration upgrade, downgrade, re-upgrade and schema drift checks. Focused tests passed 8 cases and 2 subtests in 37.34 seconds. Frontend build and JavaScript syntax passed. Temporary Node checks exercised long tab-local input, restoration without another submission, validation, example timers, return navigation and fragment selection. Verified 171 map paths, 399 top-level functions, 86 classes and 748 ingestion map links. The embeddings move preserved the implementation apart from import paths.

[Browser acceptance](../current_step_issues.md) remains open for both checkpoints. Neither script checks nor reference inspection establishes responsive layout or actual scroll restoration. The development database was left unchanged. Apply the [history migration](../../commands.md#private-retrieval-history-and-manual-cleanup) only through an authorized upgrade. No Part B checkpoint has started.
