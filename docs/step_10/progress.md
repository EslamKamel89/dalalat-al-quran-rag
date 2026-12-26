# Step 10 progress

[Specification](step_10_spec.md) · [Checkpoints](checkpoints.md) · [Open issues](../current_step_issues.md)

2026-12-24 · [Shared embedding preparation](../progress.md#step-10-preparation--2026-12-24) verified. Design and scope approved.

**Step 10 complete · 2026-12-26.** See [main review and acceptance](#main-review-and-acceptance). Earlier dated entries describe the state at each review.

| Checkpoint | Status | Evidence |
| --- | --- | --- |
| 10A.1 Public screens and shared theme | Complete | [Operator and automated verification](#main-review-and-acceptance) |
| 10A.2 Private history storage and screens | Complete | [Operator and automated verification](#main-review-and-acceptance) |
| 10B.1 Live citations | Complete | [Anonymous links and exact passage verified](#live-citation-verification). |
| 10B.2 Search and ranking | Complete | [B24 defaults adopted](#b24-adopted) after two 60-question samples and 20 unrelated controls. |
| 10B.3 API and recording | Complete | [HTTP and history verification](#api-and-recording) |
| 10B.4 Public search and acceptance | Complete | [Live public search](#live-public-search) |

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

## Dashboard layout review

2026-12-24 · The [shared dashboard layout](../../src/dashboard/templates/layouts/layout.html) now uses the public landscape and lattice in the sidebar and drawer. Section icons, breadcrumbs and shared list styling carry the theme through the private screens. Extended navigation checks across all three lists and job details. Full pytest passed 430 tests and 19 subtests in 91.03 seconds. The frontend build and isolated sidebar script checks passed. Check compact and expanded layouts, mobile navigation and keyboard focus during the [pending visual review](../current_step_issues.md).

2026-12-24 · Cloudflare served an older stylesheet with a four-hour cache lifetime. The shared layout now versions the CSS URL using the compiled file modification time. Verified byte equality through the tunnel and confirmed the compact sidebar and jobs layout in desktop Chrome. All 53 focused tests passed, including the rebuild regression. Expanded and mobile layouts remain pending.

2026-12-24 · Extended [cache busting](../../commands.md#css-and-javascript-cache-busting) to all four local CSS and JavaScript files. The shared asset URL macro reads each file’s timestamp independently. Verified all four Cloudflare responses against local files byte for byte. All 53 focused tests passed, including independent timestamp changes without an API restart.

## 10B.1 public article identity

2026-12-25 · Public citations use the IOQS upstream ID so links do not depend on local primary key allocation. The [article route](../../src/articles/routes/citations.py) resolves `/articles/64` only by `Article.upstream_id`. Keep local IDs for private diagnostics and generation ownership. The [collision test](../../src/articles/tests/test_citations.py) verifies that a different article with local ID 64 cannot be substituted. Seven citation, public preview and private detail tests passed in 12.14 seconds using disposable PostgreSQL.

## 10B.1 paragraph boundaries · 2026-12-25

Review of article 64 exposed a partial paragraph repeated by word-based overlap. Future chunking keeps each paragraph together when its own prefixed input fits. Overlap can repeat complete passages only. Existing generations and embeddings remain unchanged. The [read-only audit](../chunking_quality.md#paragraph-boundaries--2026-12-25) verified 50 randomly selected nonconsecutive articles and extended the check to all 267 active articles. All 6,482 stored slices matched. The in-memory ranges split only 49 oversized paragraphs. Retrieval quality still requires evaluation.

Added 17 parameterized and individual regression cases and updated the fixed corpus and synthetic publication expectations. Full pytest passed 450 tests and 19 subtests in 93.85 seconds using disposable PostgreSQL. Verified source map paths and affected declarations, regenerated and checked the ingestion map, and checked Git whitespace. Checkpoint review remains open.

## 10B.1 index maintenance · 2026-12-25

Added [two explicit reset actions](../../commands.md#article-index-maintenance) to the jobs list. Both share the admission lock and transactionally retire article builds. A separate manual job rebuilds the index. Development data was untouched.

The first regression run rejected a fixture job item without a valid outcome. After correcting it, full pytest passed 458 tests and 19 subtests in 94.72 seconds. Two further rebuild cases passed in the expanded 10-test reset suite (13.54 seconds). Disposable PostgreSQL, simulated IOQS responses and synthetic vectors verified both reset scopes through publication of fresh generations for unchanged articles. Verified access, confirmation, busy jobs, rollback, lock exclusion, retained history, repeat requests and cross-resource isolation. Frontend build, isolated response handling, codebase map and ingestion map checks passed. Browser interaction remains unverified.

## Dedicated dashboard Actions · 2026-12-25

The approved [Actions screen](../../src/dashboard/templates/screens/actions.html) shares the existing five-mode start flow, session logout and both confirmed resets. The original jobs controls and header logout remain. Active article jobs block start and resets while leaving logout available. See [operating instructions](../../commands.md#dashboard-actions).

Fixed a collision between navigation state and the active job ID and passed request context into the shared reset controls. The final disposable regression passed 463 tests and 19 subtests in 102.72 seconds. Tests exercise both reset locations, admission with mocked dispatch, busy controls, session-only access, navigation and logout. Frontend build, ingestion map, 179 source map paths and whitespace checks passed. Browser interaction remains unverified.

2026-12-25 · Direct public citations now allow an exact saved BUILDING passage before embedding when no active generation exists. Search eligibility is unchanged. Three disposable citation tests passed in 12.28 seconds. An anonymous GET of article 64, generation 270, chunk 6534 returned the article and highlighted markup.

## Live citation verification

2026-12-25 · [citation_urls](../../src/articles/routes/citations.py) builds both absolute links from APP_PUBLIC_ORIGIN and named public routes. Callers supply the IOQS upstream ID, generation ID and chunk ID. No HTTP request or session is required to construct links. Returning them in retrieval results belongs to 10B.3.

Read-only verification on diagnostics.rag-ai.org resolved IOQS 64 to local article 3. Anonymous GETs of `/articles/64` and `/articles/64/generations/537/chunks/13016` returned 200. Both bodies matched the complete cleaned article ignoring whitespace. Only the second highlighted the saved passage. Its stored text matched extracted offsets [0, 678) exactly. The private `/diagnostics/articles/3` redirected to login (303). These IDs describe this corpus snapshot.

All four [citation tests](../../src/articles/tests/test_citations.py) passed in 12.87 seconds on disposable PostgreSQL, including a replacement at the same chunk index, deletion, safe markup, pre-embedding access and invalid origins and IDs. Browser layout, scrolling and controls still require visual review.

The full regression passed 465 tests and 19 subtests in 99.96 seconds. The focused run above also covered the final deleted-passage assertion added after regression collection. Verified 179 codebase map paths, ingestion map consistency and Git whitespace.

The staging review extended coverage to all three ID arguments, the maximum signed bigint and a trailing slash on the public origin. All four citation tests passed again in 12.34 seconds.

## Candidate lookup

2026-12-25 · 10B.2 · [search_candidates](../../src/retrieval/services/search.py) accepts up to 8,192 characters before trimming, rejects blank questions and requires an integer candidate limit from 1 through 100. These are provisional bounds. Version v1 resolves the active embedding model once and sends the trimmed question alone. The shared adapter enforces its model token limit. Provider failures propagate separately from empty results.

[find_article_candidates](../../src/retrieval/repositories/candidates.py) checks vector dimensions and filters by model, article ownership and active complete generation before limiting. It returns whole passages with source metadata. Unrounded L2 distance determines order, then chunk ID breaks ties. The static search preview shows cosine similarity to three decimals so higher scores mean closer matches. For unit vectors this preserves the underlying ordering before rounding.

At the end of the candidate batch, corpus evaluation and ranked selection were still pending. Public search still uses examples. Live submission and API responses belong to later checkpoints.

The full regression passed 467 tests and 19 subtests in 98.37 seconds. A separate run of the [candidate tests](../../src/retrieval/tests/storage/test_candidates.py) and [public previews](../../src/public/tests/test_pages.py) passed all four tests in 12.19 seconds, including the final cross-article ordering assertion. Mocked embeddings and disposable PostgreSQL covered input bounds, model mismatch, close scores that round alike, ties, eligibility and failure propagation. Verified 182 source map entries and ingestion map consistency.

### 10B.2 environment configuration

The API receives all [five limits](../../commands.md#retrieval-settings) from Compose. Both search entry points now use Settings. Each RetrievalConfig captures the resolved model and candidate limit together with the four selection limits. Selection checks unrounded similarity, token cost, article diversity and overlap. The defaults were provisional at this stage. Public search still uses examples.

Settings, Compose, candidate and embedding checks passed 26 tests and 26 subtests. The expanded Compose configuration test also passed separately with five non-default overrides in production and development. A disposable dotenv file supplied the ranked search limits against disposable PostgreSQL with simulated embeddings.

### Ranked selection

2026-12-25 · [search_articles](../../src/retrieval/services/search.py) uses the same configuration for candidate lookup and [selection](../../src/retrieval/services/selection.py). It keeps database order and accepts scores equal to the minimum. It skips passages with unknown, nonpositive or over-budget token counts so a later whole passage can still fit.

Within one article, identical text is suppressed even without offsets. For distinct text in one generation, sharing at least half the shorter range counts as a duplicate. Different articles may quote the same text. Selection stops at the global count or below the relevance threshold.

The initial tests used simulated embeddings. See the [corpus evaluation](#corpus-evaluation) for the original limits. The public form, API and recording remain outside this batch.

Full regression passed 470 tests and 28 subtests in 94.99 seconds. New selection tests cover the inclusive similarity threshold, missing offsets, repeated text within and across articles, the global cap and empty input. Verified 183 source map paths, ingestion map consistency and 263 local documentation link targets.

### Corpus evaluation

See also the [60-question report](retrieval_60.md) and [replay data](retrieval_60.csv). The expanded review found complete support in 47 of 60 result sets and in 31 first passages. It used a separate sample of 20 articles and retained the same limits.

2026-12-25 · Retrieval v1. PostgreSQL sessions were read-only. The active snapshot had 4,383 chunks averaging 852 stored tokens (94–960). The configured model ID was 2 with 3,072 dimensions. Each question was embedded once. For each call to search_candidates, fetch 48 eligible rows, then run select_passages on the first 24 with the original limits (6 passages, 2 per article, 4,000 tokens, minimum similarity 0.35). Reuse the same ordered rows for each comparison. No stored vectors or history records changed.

Expected IOQS articles were chosen by topic before search. Rank refers to the first selected passage from that article. Best cosine is the highest candidate similarity before filtering, displayed to four decimals.

| Question | Expected IOQS | Rank | Best cosine | Passages | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| ما الفرق بين منه وفيه؟ | 64 | 2 | 0.3562 | 2 | 1,762 |
| ما الفرق بين الآيات المحكمات والمتشابهات؟ | 64 | 1 | 0.6289 | 5 | 3,655 |
| ما معنى النسخ في القرآن؟ | 116 | 1 | 0.6282 | 3 | 2,445 |
| ما دلالة المطر في القرآن؟ | 124 | 1 | 0.6641 | 5 | 3,914 |
| ما الفرق بين طاعة الرسول واتباعه؟ | 237 | 1 | 0.6809 | 4 | 3,403 |
| كيف يوزع القرآن المواريث؟ | 346 | 1 | 0.5450 | 3 | 2,663 |
| كيف أغيّر كلمة مرور شبكة الواي فاي؟ | — | — | 0.2349 | 0 | 0 |
| ما عاصمة الأرجنتين؟ | — | — | 0.1422 | 0 | 0 |

**Article 64 review case.** Chunk 25374 from IOQS 530 ranked first (L2 1.13475) despite lacking both terms in the passage. Chunk 22767 from IOQS 64 ranked second (1.13629) and opened with «أولا: الفرق الجوهري بين «منه» و«فيه»». Its section was null. Chunk 22766 followed at 1.14305, below the similarity floor. Recheck this ordering and missing section during the Step 14 comparison. IDs describe this snapshot only.

**Pilot decision.** The original limits were retained for comparison and later superseded by [B24](#b24-adopted).

- A 0.35 floor kept the explanation at about 0.354 and rejected both controls. At 0.40 the first question returned nothing.
- With 12 or 48 candidates instead of 24, each alternative changed the selected IDs on three topical questions. The 24-candidate window already recovered every target within two ranks. The extra results have no demonstrated relevance advantage.
- Two passages per article kept a second passage from the expected source on five questions. One per article would remove those. Six total leaves room for shorter passages. The observed maximum was five, so this sample does not establish an optimal cap.
- A 3,000-token budget reduced the result count on three questions. At 6,000 tokens three questions reached six passages. Keep 4,000 as a bounded middle ground.

This small title-guided sample measures expected article presence. It does not establish passage precision, general recall or answer quality. Public submission and recording remain pending.

### Retrieval limit comparison

The [60-question comparison](retrieval_60_ab.md) found complete evidence for 47 questions with Current, 51 with A and 54 with B. First-position coverage remained 31/60. The trials ran in memory and left the defaults unchanged.

### B24 validation on different articles

[New sample and controls](retrieval_b24_validation.md) · [Paired results](retrieval_b24_validation.csv). On 60 new questions from 20 different articles, Current provided complete evidence for 48 and B24 for 52. Both had 34 first-passage answers and returned no passages for all 20 controls. B24 used 72.1% more stored tokens. The [comparison report](retrieval_60_ab.md#validation-on-different-articles) includes both samples. The validation ran without changing defaults.

### B24 adopted

2026-12-25 · The user chose [B24 defaults](../../commands.md#retrieval-settings) for the four additional complete answers on the second sample. Keep 24 candidates and minimum similarity 0.35. Raise the passage limit to 8, the per-article limit to 3 and the token budget to 6,800. The original proposal to test a smaller context remains separate. [Step 11 semantic reranking](../spec.md#semantic-reranking-by-chatgpt) will prioritize evidence after delivery and leave the B24 context budget unchanged.

Staging review recomputed the totals from 60 baseline rows, 240 profile rows and 80 paired validation rows. The held-out sample used different articles. Stored token totals rose from 202,631 to 348,747 (+72.1%). All B24 validation rows respected the passage, article and token limits. This review used the recorded grades without repeating provider calls. Settings, retrieval and Compose tests passed 13 tests and 26 subtests in 34.59 seconds.

### API and recording

2026-12-25 · [POST /retrieval/articles](../../commands.md#article-context-api) invokes [retrieve_articles](../../src/retrieval/services/context.py) once. It assembles ranked evidence and absolute citations before saving the submitted question, channel, outcome and ordered ID/score pairs in a separate transaction. Invalid requests do not create history. The embedding adapter distinguishes oversized input from provider failures. Public search remains static until 10B.4.

Full regression passed 472 tests and 28 subtests in 96.16 seconds. [HTTP tests](../../src/retrieval/tests/storage/test_context.py) used mocked embeddings and disposable PostgreSQL. They followed both links for each result, checked the saved order, exercised empty results and failures, and forced a database constraint failure during history commit without changing the successful response. Verified 186 source map paths and regenerated the ingestion map. No live Postman request or development migration was performed.

Staging review added repeated independent HTTP requests and compared serialized service evidence with the HTTP response. The shared service recorded a separate simulated MCP-channel call. No MCP transport was involved. The full suite passed 473 tests and 28 subtests in 100.30 seconds. Black reformatted 96 files and its final check passed on all 148 Python files. Pyright reported zero diagnostics across the six API-related modules. Verified 186 source map paths and regenerated the ingestion map after formatting.

### Live public search

[100 Arabic questions for manual search testing](search_questions_ar.md) · Includes paired formal and Egyptian Arabic prompts and unrelated controls.

2026-12-25 · The landing form hands one question to [the search page](../../assets/js/public.js) through tab-local storage. GET /search loads no results. HTMX sends the question in the POST body to [search_results](../../src/public/routes/pages.py). The shared service records channel public. The [escaped fragment](../../src/retrieval/templates/partials/results.html) preserves rank, repeats titles and links to exact passages on the current origin. The current browser history entry keeps the draft, rendered results and scroll position. The standalone reader preview remains available.

Full regression passed 474 tests and 28 subtests in 98.55 seconds. HTTP checks compared cards with API evidence and saved scores, followed both passages and checked validation, empty results, provider failure and escaping. The frontend build, Black, Pyright on three changed modules, 187 source map paths and ingestion map check passed. Isolated JavaScript checks with simulated browser objects exercised one-time handoff, duplicate prevention, error states, retry and restoration.

The [earlier corpus checks](#corpus-evaluation) and [B24 validation](retrieval_b24_validation.md) provide relevance and limit evidence. A read-only GET verified article 64, generation 1071, chunk 22767 against stored offsets and highlighted text. No new paid query, ingestion or migration ran. Browser checks remain open in [current issues](../current_step_issues.md). Step 10 remains in progress.

The revised public cards show three lines initially. Each card toggles the full passage locally and keeps a separate link to the highlighted article. The saved card markup includes expansion state. Six focused tests passed. Browser interaction remains pending.

Staging review verified full escaped passage text, distinct article counts, rank badges, optional section labels and separate toggle targets in the rendered fragment. Full regression passed 475 tests and 28 subtests in 98.69 seconds. Black checked 148 Python files. The frontend build, JavaScript syntax, Pyright on three changed modules, 187 source map paths and ingestion map verification passed. The manual list contains 100 distinct numbered prompts. Browser acceptance remains open.

## Main review and acceptance

### Operator verification · 2026-12-26

The operator confirmed that all manual checks for 10A.1, 10A.2 and 10B.4 passed. This includes desktop, tablet and phone layouts, Arabic text, long questions, reader controls and selected-only highlighting. Private verification covered the protected dashboard link, login, history pagination and detail, expanded and compact navigation, mobile drawer and shared theme.

One landing submission produced one public search and one history row. The operator checked order, scores, counts, empty and invalid submissions, errors and retry, independent expansion by mouse and keyboard, and the dedicated passage link. Returning by the reader link and browser Back preserved the draft, expanded cards, results and scroll position without another provider call or record. These are operator observations. The main review separately checked the form, rendering, history writes and JavaScript state transitions.

### Independent verification · 2026-12-26

- Reproduced an invalid 200 when an active pointer referenced a BUILDING generation. The [reader](../../src/articles/routes/citations.py) now requires COMPLETE for an active citation. Only a missing pointer permits the exact pre-embedding BUILDING case. [Regression coverage](../../src/articles/tests/test_citations.py) verifies both outcomes.
- Extended [maintenance tests](../../src/ingestion/tests/storage/test_index_reset.py) for header authorization without a session and busy controls on both screens. Extended [public request coverage](../../src/retrieval/tests/storage/test_context.py) for channel ownership, question preservation, empty matches, provider call count and failure caching.
- The typed candidate query uses SQLModel Select and exec with pgvector’s L2 operator. It retains eligibility before limiting, distance and chunk ID ordering and full precision. The original fixture and migration coverage ran against disposable PostgreSQL. No development reset, ingestion, paid embedding or migration was performed.
- Independently checked [60 baseline rows](retrieval_60.csv), [240 profile rows](retrieval_60_ab.csv) and [80 paired rows](retrieval_b24_validation.csv). B24 improved complete evidence from 47 to 54 on the original 60 and from 48 to 52 on the disjoint second sample. It lost no complete answers there. Both profiles rejected all 20 unrelated controls. First-passage completeness stayed at 34/60 on that sample. B24 used 348,747 stored tokens versus 202,631 (+72.1%). Keep the approved 24 candidates, eight results, three per article, 6,800 tokens and 0.35 floor.
- A read-only development transaction verified Alembic revision `499fe46250f3`, the history table and 4,383 active article chunks averaging 852 stored tokens rounded. Earlier snapshots remain historical.
- Final suite passed 475 tests and 28 subtests in 97.69 seconds without warnings, including Compose, migration upgrade, downgrade, re-upgrade and drift checks. Black passed all 148 Python files. Focused Pyright passed 24 modules with zero diagnostics. The frontend build, both JavaScript syntax checks and isolated state checks passed. Verified 187 source paths, 446 functions, 96 classes and 779 ingestion map links. The main review found no outstanding Step 10 blockers.
