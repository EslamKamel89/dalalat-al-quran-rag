# Step 10 — Public article search and private retrieval history

Approved 2026-12-24. [Checkpoints](checkpoints.md) · [Progress](progress.md) · [Evidence contract](../spec.md#article-context-response-for-fastapi-and-mcp)

## Scope and delivery

Visitors search **دلالات القرآن** for relevant article passages. Administrators inspect past requests. Return evidence only. ChatGPT handles answers and conversation. Tags and explanations are future resources. Keep article identity distinct from chunk identity and isolate article-specific presentation. Keep the backend ranking deterministic. [Semantic reranking by ChatGPT](../spec.md#semantic-reranking-by-chatgpt) belongs to Step 11 MCP tool instructions. Exclude placeholders and additional resource types.

- **Part A, autonomous.** Build the landing page, shared theme and navigation, static search and article screens, diagnostic storage migration and working private list and detail screens. Start with styled templates and use the approved references without intermediate approval pauses. Exercise history using disposable fixtures. Demonstrate the landing-to-search handoff without live search, provider calls or recording. Clearly distinguish examples from real results.
- **Part B, reviewed batches.** Follow the normal entry-point-first workflow and pause after each batch. Connect article reads, question embedding, search, ranking, API, recording and live public results. Preserve approved templates. Test each checkpoint before advancing.

## Shared design and access

Use the [supplied logo](logo_ios.png). Apply one shared daisyUI theme across public pages, login and dashboard. The Flutter palette uses primary `#47005E`, deep purple `#350046`, light grays `#F3F3F6` and `#F2F3F6`, and medium gray `#C2BEBE`. Preserve readable contrast. No theme switch anywhere. Keep styles in frontend assets. Use subtle transitions and respect reduced motion.

`src/public/` owns the landing page and shared public layout. Public text, controls and errors are Arabic RTL. Use classical headings and modern body type such as Amiri and Tajawal. Keep login and the private dashboard English LTR with Arabic content isolated RTL. Preserve existing dashboard sessions, management authorization and CSRF protections.

Public search requires no login and has no application rate limit. Each submission can incur embedding costs. Bound individual inputs and retrieval work independently of traffic volume. Do not expose provider credentials, private diagnostics or raw errors.

## Landing page

[Approved desktop, tablet and phone layouts](landing-responsive.png)

Serve `/` to everyone, including signed-in administrators, replacing the jobs redirect. Use the illustrated purple landscape, delicate Islamic geometry and centered single-line search. Simplify the arch on tablet and remove it on mobile. Use a two-line mobile heading, icon-only mobile search button with an Arabic accessible name, and stacked footer.

- Heading — **استكشف دلالات القرآن**
- Introduction — اطرح سؤالك وابحث في مقالات دلالات القرآن للوصول إلى النصوص الأكثر ارتباطًا بما تبحث عنه.
- Search — **بحث**. No example questions or extra sections.
- Minimal footer — platform name, short description, copyright, search link and discreet dashboard link to `/diagnostics/ingestion/jobs`. Its existing guard handles login.

## Public results

[Approved responsive results](results-responsive.png)

Opening `/search` directly shows a brief introduction and empty field. Submitting from the landing page opens results immediately without a second submission. Carry the question in the request body. Keep questions and diagnostic IDs out of URLs. Use a compact header, light gray background and white cards. Keep the editable question at the top in a non-sticky multiline field that grows up to a maximum height and then scrolls internally.

- Each submission replaces prior results independently. Show animated skeleton cards and a brief Arabic loading message, with distinct validation, provider failure and retry states.
- Show the submitted question, returned chunk count and distinct article count. Render one clickable card per ranked chunk, repeating article titles as needed. Show up to three lines initially. Clicking a card or activating its toggle expands or collapses the full passage independently. Keep rank, cosine similarity (higher is closer) and a dedicated article link visible in either state. Rank by ascending unrounded L2 distance, breaking ties by chunk ID. For unit-length embeddings derive display similarity as `1 - distance ** 2 / 2` and round only for display. No grouping, server-side truncation or visitor-adjustable limits.
- For no matches display «لم نعثر على نتائج ذات صلة بسؤالك. جرّب إعادة صياغته أو استخدام كلمات أخرى.»
- Return from an article to the same results and scroll position without another search, embedding charge or history write. Keep restoration local to navigation. No public history or shareable search records.

## Article reading and citations

[Approved responsive article reader](article-responsive.png)

`src/articles/` owns public article and exact-chunk routes. Use the IOQS `upstream_id` for the article in both public links. Resolve it to the current local article before checking generation and chunk ownership. Generate absolute links from named routes and the configured public origin. An article link shows the full article without highlights. The dedicated article button opens the exact cited generation and chunk, scrolls to it and highlights only that passage in light purple. Validate ownership and generation. Show removed, superseded or unavailable status when appropriate. Never substitute a newer passage.

Direct public chunk links also work before embedding when the article has no active generation and the requested build is BUILDING. Require matching article ownership and exact current text offsets. Reject failed builds and inactive completed generations. A retired or superseded passage is gone. This reader exception does not change search or history eligibility.

Render the complete sanitized HTML once inside a dedicated classed div. Scope descendant styles to it. Map stored offsets through production passage extraction to visible text nodes, preserving headings, lists, tables, quotations and inline markup. Do not slice raw HTML by text offsets or duplicate overlapping text. Provide font size controls, highlight visibility and copy passage link. Omit previous and next match controls. Direct links work without a search session.

## Retrieval and API

`src/retrieval/` owns one stateless service shared by the public form, question API and later MCP tool. Reuse `src/embeddings/` for the registry, provider and vector operations. Validate one question, resolve one versioned configuration and embed plain query text. Match the exact model and dimensions. Filter to live articles and their active complete generations before limiting candidates. Bound expansion, rank deterministically with stable ties and suppress near-duplicate overlap while allowing distinct passages from the same article.

Load the [five retrieval settings](../../commands.md#retrieval-settings) from the environment. Each question gets one RetrievalConfig with the resolved embedding model, candidate limit and SelectionLimits for result count, per-article count, token budget and minimum cosine similarity. [B24](retrieval_b24_validation.md) defaults to 24 candidates, up to 8 passages, at most 3 per article, 6,800 tokens and minimum cosine similarity 0.35. See the [chunking audit](../chunking_quality.md) for passage examples. Reject invalid or excessive settings. Respect relevance, diversity and context budgets. Allow fewer matches or an empty list.

Return full text, rank, scores and metrics, title, local and upstream article IDs, generation ID, chunk ID and index, section, offsets, token count, embedding configuration, retrieval version and absolute article and chunk URLs. Mark unknown optional fields explicitly. Keep public cards simpler than the API response.

### Question API

[POST /retrieval/articles](../../commands.md#article-context-api) accepts only a JSON question. Each result has a one-based rank, unrounded cosine score, L2 distance, labeled metrics, citation URLs and source metadata. Nullable metadata stays explicit. The API fixes the channel to `api`. Invalid submissions return 422 before recording. Retrieval failures return a generic 503 and valid queries without matches return an empty list.

## Private retrieval history

Record each public search, direct API request and future MCP invocation once at the shared retrieval boundary, including empty results and failures. Capture the submitted question, not a generated answer or conversation. A future MCP record reflects the query sent to the tool, which may differ from the original user prompt.

- Store only the question and ordered chunk IDs with their numerical scores as diagnostic content. Use minimal record metadata for identity, time, request channel and outcome so administrators can distinguish empty results, failures and MCP calls. Do not store chunk bodies, full payloads, query vectors, credentials, IP addresses or exception details. Preserve historical IDs independently of chunk deletion.
- Provide session-protected, paginated newest-first history and detail screens. Show the stored question, outcome, ordered IDs and scores. Resolve available current titles and text separately and label them as current. Missing chunks stay visible by ID. Historical text can change or disappear. Never present reconstructed content as an original snapshot.
- Keep records indefinitely until manual cleanup. Document explicit operator cleanup without scheduled deletion. No public recording notice or public access to history. Questions may contain personal information. Keep them out of logs and restrict access to administrators.
- Recording is best effort. Isolate write failures, issue a safe diagnostic and preserve the original result or error. Keep recording separate from ranking so it can be disabled later without changing retrieval. Do not record navigation, fixture previews or history reads.
