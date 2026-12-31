# Dalalat Al-Quran RAG Project Specification

**Rule 1 — Simplicity comes first.** Choose the smallest implementation that supports the normal workflow and protects access and committed data. Defer rare conflicts to manual repair. Avoid speculative infrastructure, schema changes and automation. Raise only blocking decisions or serious risks.

This document defines the project architecture, rollout, API contracts, operating behavior, and engineering requirements. [erd.dbml](erd.dbml) is the single source of truth for the database design. First-release article behavior is specified separately where it differs from the requirements for later resources. Items listed in [Implementation decisions still open](#implementation-decisions-still-open) have no approved value or design yet.

| Working on | Read |
| --- | --- |
| Application foundation | [Scope and rollout](#1-scope-and-rollout), [Application and deployment architecture](#2-application-and-deployment-architecture) |
| Ingestion and storage | [Source API contracts](#3-source-api-contracts), [PostgreSQL data model](#4-postgresql-data-model), [Content cleaning and chunking](#5-content-cleaning-and-chunking), [Synchronization and background processing](#6-synchronization-and-background-processing) |
| RAG behavior | [Retrieval configuration and evidence assembly](#7-retrieval-configuration-and-evidence-assembly), [Interpretive Rules](#8-interpretive-rules), [Conversation state and model-visible memory](#9-conversation-state-and-model-visible-memory), [Answering and API response](#10-answering-and-api-response) |
| Engineering workflow | [Repository navigation and diagnostics](#11-repository-navigation-and-diagnostics), [Testing and verification](#12-testing-and-verification) |

## 1. Scope and rollout

The application answers questions using relevant passages from API-backed articles, tags, and verse explanations. The backend selects bounded passages and retrieves applicable interpretive Rules separately. The answering model uses that context and can look up exact Quran verses. Supporting evidence, interpretive Rules, and canonical verse text retain distinct roles in the response.

1. Build the RAG functions in the service layer. Integrate IOQS articles as the first content resource. Generalize the article flow in Step 13, integrate tags in Step 14 and add verse explanations (Ayat) in Step 15.
2. Expose article context retrieval through FastAPI for testing. Keep the protected manual enqueue and recovery endpoints separate from retrieval.
3. Expose the same article context retrieval through a stateless MCP tool that ChatGPT can call. Return a ranked list of chunks and trace metadata. ChatGPT handles conversation and answer generation. Application-managed answering, exact verse lookup, Rules retrieval, and persisted conversation memory are separate from this milestone.
4. Follow the [Step 11 checkpoints](step_11/checkpoints.md). Establish a permanent hostname, finish the MCP server and register it privately in ChatGPT. Verify Arabic answers and passage links. In Step 12, deploy to AWS EC2 and verify the integration on the production host. Deploy Steps 13 and 14 together to EC2 after tags pass acceptance. ChatGPT Store publication and AI-assisted cleaning are [archived](archive/steps_13_14.md). Follow the [active roadmap](master_plan.md#active-roadmap). Scheduling, additional editorial tools and a standalone ingestion report are deferred.

Test all changed behavior within each step before advancing. Test the service as it is built, then test the FastAPI and MCP integrations when each is added. See [Testing and verification](#12-testing-and-verification).

## 2. Application and deployment architecture

| Area | Specification |
| --- | --- |
| Application interfaces | FastAPI for HTTP and an MCP server for the later ChatGPT integration |
| Repository structure | Feature folders under `src/`, each containing its own routes, MCP tools, models, services, and related code as needed |
| Shared infrastructure | Application wiring, shared configuration, and diagnostics outside feature folders |
| Environments | Docker Compose for local development and production |
| Local Python environment | Use Python’s built-in `venv` for local dependencies, tooling, and tests run outside Docker Compose. Create it with `python -m venv .venv`. |
| Database | PostgreSQL with pgvector enabled through the `vector` extension |
| Data access | SQLModel with async sessions for application database access |
| Application migrations | Alembic configured to run through an async database connection |
| Ingestion scheduling | APScheduler with a single schedule owner, an explicit timezone, and a configurable interval |
| Background work | Dramatiq workers and Redis as the message broker |
| Durable ingestion state | PostgreSQL for job state, atomic claims, progress, and recovery |
| Conversation state | LangGraph with the supported PostgreSQL checkpointer |
| Evidence selection | Backend vector retrieval with deterministic filtering and context assembly |

Keep the RAG behavior in the service layer so FastAPI and MCP can use the same implementation. Use Docker Compose to run the application and ingestion stack in development and production. Expose the protected manual enqueue endpoint in development and production. Keep it available after scheduled scans begin. Both triggers use the same article synchronization service. Start the article milestone with the manual trigger and defer periodic scheduling beyond the current release.

### Administrator sessions and public access

Replace global middleware with FastAPI dependencies selected by route responsibility, independent of HTTP method. Dashboard and diagnostic pages and HTMX polling fragments require an administrator session cookie. Management actions (enqueue, recover, cancel, replace, repair and index maintenance) and diagnostic JSON APIs accept either a valid Authorization header using APP_AUTHORIZATION_SECRET or a valid session cookie. Authenticate before job lookup or mutation. Share services and action endpoints between Postman and the dashboard. Routers may select JSON or HTMX responses independently of authentication.

Configure both methods independently. Keep public routes and the application available during configuration or Redis failures. Fail closed for the affected method. Return 503 when login or required authentication is unavailable. A valid header works without session storage, including PostgreSQL-only cancellation. Preserve durable admission and normal broker failure responses during Redis outages.

Keep minimal health, login and its assets, MCP, citation reads, article context retrieval and dedicated RAG testing endpoints public, including POST requests. Public handlers must work without an administrator cookie or session lookup and expose no management operations. Bound request sizes, rates and expensive retrieval work. A RAG testing API being public does not make a diagnostics screen public.

- Configure one administrator through `.env` using `ADMIN_EMAIL`, `ADMIN_PASSWORD_HASH` (Argon2id) and `SESSION_TTL_SECONDS` (default 86400). No registration, user table or password reset. Compare a supplied login Origin directly with `APP_PUBLIC_ORIGIN` independently of Host. Require CSRF even without Origin. When APP_IP_RATE_LIMIT_ENABLED is true, limit CSRF-validated POST `/login` requests per client address using `APP_LOGIN_MAX_ATTEMPTS` (default 5) per fixed Redis window of `APP_LOGIN_WINDOW_SECONDS` (default 60). Before issuing a session, return generic credential errors and reject cross-site login submissions.
- On successful login issue a fresh opaque random session ID. Store the session in a separate Redis key namespace with a fixed TTL. Set a host-only cookie with Path=/, HttpOnly, SameSite=Strict, matching expiry and Secure over HTTPS in production. Encrypt transport through the origin. Never expose passwords or session IDs in page content, scripts, URLs or logs.
- Require CSRF for login and cookie-authenticated mutations, including POST `/logout`. A valid API header exempts shared actions from CSRF. Login sets a separate readable admin_csrf cookie bound to the random session ID. Cookie mutations require its value in X-CSRF-Token and any supplied Origin must match APP_PUBLIC_ORIGIN. Logout requires a live session and CSRF, revokes only that Redis session and returns 204 clearing both cookies. Storage errors return 503 without claiming logout succeeded. Invalidate existing sessions on credential rotation. Distinguish session storage failure (503) from absent or expired sessions.
- If the session is missing or expired and no valid alternative credential applies, redirect page navigation to `/login`, use a full HTMX redirect for fragments and return 401 for API calls. Reject failed CSRF checks with 403. After login return only to a validated local GET page. Never replay a mutation. Keep authenticated responses out of shared caches.

### Feature directory layout

The only file allowed directly under `src/<feature>/` is `__init__.py`. Place every other file in a subdirectory that reflects its role, such as `routes/`, `services/`, `models/` or `tests/`. This applies to `src/core/` too, including shared settings in `src/core/config/settings.py`.

### HTML pages and feature ownership

For every new HTML page, deliver the UI before the page’s routes, data bindings and interactions. Apply this workflow to future features as well as diagnostics, citations, reports and job monitoring.

[Step 10 Part A](step_10/step_10_spec.md#scope-and-delivery) uses approved mockups and autonomous implementation. It retains static templates first, defers live public search and reader integration to Part B and skips intermediate approval pauses.

1. **Static UI first.** The temporary discussion writes the complete template directly under `src/<feature>/templates/screens/` and gives the user its path. Include all markup, responsive Tailwind CSS and daisyUI styling, accessible controls, English LTR dashboard layout with Arabic RTL content and representative fictional content. Show relevant visual states with static examples. Use inert controls. Omit live requests, polling, HTMX, Alpine.js and their script imports. If a shared wrapper automatically loads scripts, use a standalone static shell matching its layout and stylesheet for this checkpoint.
2. **Review.** Pause for the user to read and adjust the template. Wait for confirmation, then inspect the actual file, including untracked changes, before continuing.
3. **Integration within the same checkpoint.** Return to the page entry point. Extend the shared Jinja2 wrapper, replace examples with escaped data, and add HTMX and Alpine.js where needed. Reuse the reviewed markup and styles. Remove any temporary shell, sample data and inert placeholders before delivery.

The following ownership and asset rules describe the integrated pages.

Every `src/<feature>/templates/` directory contains `layouts/` for inherited shells, `screens/` for full pages, `partials/` for HTMX response fragments and `components/` for reusable includes and macros. Keep the template root free of HTML files. Keep article fields, routes and reader labels in `src/articles/templates/` and ingestion reports in `src/ingestion/templates/`. Reuse [dashboard diagnostics, job controls, result cards, history rankings and the public reader](step_13/checkpoints.md#shared-ui-boundaries). Dashboard screens extend the shared dashboard shell at `dashboard/templates/layouts/layout.html`. Keep other feature templates independent. Reserve `src/core/templates/` for feature-independent templates.

Resolve template names relative to `src/` with HTML autoescaping enabled. Extend `core/templates/layouts/page.html` with a plain-text `page_title` and a `content` block. Override `actions` and `notices` as needed. For custom layouts extend `core/templates/layouts/base.html` and override `body`. Use English only for the admin interface, including login, navigation, errors, accessibility labels, dashboard screens and HTMX fragments. The shared document defaults to `lang="en"` and `dir="ltr"`. Use code and database terminology for field labels and preserve enum values such as `chunk_only`. Keep Arabic article titles, rendered bodies, sections, passages, chunks, historical titles and reconstructed embedding inputs in isolated `lang="ar" dir="rtl"` elements. Keep raw HTML, identifiers and vectors LTR. Preserve the stored text and the production embedding format. HTMX responses return feature fragments without duplicating the shell or scripts.

Step 10 replaces the original emerald palette with one [shared purple daisyUI theme](step_10/step_10_spec.md#shared-design-and-access) for every layout, page and fragment. Use daisyUI components and semantic colors such as `btn-primary`, `bg-base-100`, `text-base-content` and `alert-error`. Use Tailwind utilities for spacing, layout, sizing and responsiveness. Keep theme selection in `src/core/templates/layouts/base.html`. Avoid hardcoded colors, named palette utilities and per-page theme overrides. Prohibit embedded stylesheets and inline style attributes. Only the shared base layout loads styling assets. The 9.2F.4D preview used CDN assets. From 9.2F.4E serve the compiled stylesheet locally. Include the selected daisyUI theme in the compiled production stylesheet. Define any future brand colors centrally through daisyUI theme variables. Authentication and dashboard layouts live in their feature templates. Keep frontend sources in `assets/`. Compile `assets/css/app.css` using classes across shared and feature templates. Serve only browser-ready output from `src/static/` under `/static/`, organized into `css/`, `js/` and `fonts/`. See [build commands](../commands.md#frontend-assets). Use Alpine.js for local UI state and HTMX for server-rendered updates. Serve the stylesheet, `alpine.min.js` and `htmx.min.js` through the shared named `static` route. Keep page-specific behavior within its feature.

### IP-based rate limiting

`APP_IP_RATE_LIMIT_ENABLED=false` is the default for all client-IP rate limits. Login currently uses this setting. When disabled, login skips the IP lookup and Redis attempt counter. CSRF checks, password verification and Redis-backed sessions remain required.

Before exposing login through a reverse proxy, verify that the app receives reliable client IPs from trusted proxies and enable throttling with `APP_IP_RATE_LIMIT_ENABLED=true`, or enforce equivalent limits at the proxy. The default login limit is five submissions per address per 60 seconds, configured with `APP_LOGIN_MAX_ATTEMPTS` and `APP_LOGIN_WINDOW_SECONDS`. Recreate the API container after changing these settings.

### Deployment and data transfer

Step 11 uses `https://dalalat.rag-ai.org` for ChatGPT and citations, initially through the existing named tunnel and later backed by EC2. Route MCP at `/mcp/` and keep `/` as the public landing page. Allow MCP and citation reads independently of administrator sessions. Apply access controls by path and verify them through the tunnel. Keep diagnostics session-protected, management authenticated and reports, PostgreSQL and Redis private.

For the first production release use a single EC2 host, GitHub pull and Docker Compose with runtime environment injection. Keep secrets out of Git, shell history and diagnostics. Keep the permanent hostname through cutover and generate absolute HTTPS links from `APP_PUBLIC_ORIGIN` in the [private production environment file](deployment.md#production-configuration). Verify the manual enqueue route requires the production secret and encrypted transport through to the origin.

The [development stack](../commands.md#development-dashboard-access) runs its own connector with `DEV_TUNNEL_TOKEN` and no published API port. Keep its hostname and credentials separate from production.

Use a dedicated [production tunnel](step_12/step_12_spec.md#network-and-access) to reach `http://api:8000` inside Compose. Keep all host ports for application services closed. Verify encrypted tunnel transport, host filtering and private route protection before cutover.

Initialize the verified empty EC2 database with Alembic and only the system seeder. Leave the Mac database and its histories untouched. The operator triggers fresh IOQS ingestion manually, generating new embeddings at API cost. Do not load demo fixtures or import Redis queues. Keep production PostgreSQL authoritative for application state after cutover. Back up and migrate it in place on later releases. IOQS remains the upstream article source. Keep scheduling disabled at cutover. Scheduling remains deferred.

## 3. Source API contracts

### 3.1 Articles

Use `GET https://ioqs.org/control-panel/api/v1/get-mcp-articles/{limit}/{page}`. The two path segments specify the page size and one-based page number. For example, `/1/2` requests the second page with a limit of one.

The [IOQS article client](../src/articles/clients/ioqs.py) fetches and streams pages. [Pagination checks](../src/ingestion/services/pagination.py) verify page metadata, stable totals and unique IDs before each yield, then check final coverage before reconciliation.

Use the HTTPS endpoint and construct the next request by incrementing the page segment in the path. In live samples, following the pagination query parameter on the page-one path returned page one again. Generated links can also use HTTP. Validate the returned page and pagination metadata when tracking scan coverage.

| Response area | Observed fields and behavior |
| --- | --- |
| Listing | `data` contains article records. `current_page`, `last_page`, `from`, `to`, `total`, and `per_page` describe pagination. A sample returned `per_page` as the string `"1"`. |
| Pagination links | The envelope includes `path`, `first_page_url`, `last_page_url`, `next_page_url`, `prev_page_url`, and `links`. Link entries include `url`, `label`, and `active`. |
| Identity and content | `id` is the integer upstream article identifier, `name` is the title, and `description` contains the article HTML or a placeholder such as `---`. Samples include long RTL HTML. |
| Lifecycle and timestamps | Records include `created_at`, `updated_at`, and `deleted_at`. Sample timestamps are UTC with six fractional digits. Preserve their precision. Sample records included null `deleted_at`. |
| Other observed fields | Samples include `lang_id`, `seq`, `series`, `parent`, `created_by`, `enabled`, and `file`. Both enabled and disabled records were observed. |
| Citations | Sample records contain no canonical article URL field. Use the implemented internal article route for citations. |

The observed request, sample response, pagination probes, and headers are documented in [Data API observations](data_api_ssot.md). This spec governs application behavior. Stable ordering, rate-limit details, page-size bounds, deletion and restoration semantics, and authoritative inventory coverage have yet to be verified.

### 3.2 Tags and verse explanations

Use the [observed IOQS contracts](data_api_ssot.md#verse-explanations-and-tags). Both endpoints take `{limit}/{page}` in the HTTPS path. Validate each resource’s envelope and records. Scope the integer IOQS `id` to its resource. Allow null `created_at` and require a valid `updated_at` for both new resources. See [synchronization](#63-later-resource-synchronization) for failure and deletion rules.

| Resource | Input mapping | Title and embedding context |
|---|---|---|
| Tag | `get-mcp-tags` supplies `name` and nullable `description` HTML | Use the entire name, including slashes, as one title in every chunk’s embedding input. |
| Verse explanation | `get-mcp-ayat` supplies `surah_name`, `verse_number`, `verse_key` and nullable `explanation` HTML | Label the passage with the surah and verse. Include surah name, verse number, verse key, section heading when available and passage text in each embedding input. |

Use semantic retrieval for Ayat. Preserve the verse key as a reference. Exact lookup and canonical Quran text are outside Steps 13–15. Attribute the source to IOQS and avoid inferring an individual author from the verse reference.

## 4. PostgreSQL data model

The [database ERD](erd.dbml) defines the article milestone's tables, columns, types, enum values, constraints, and relationships. Use it when writing or reviewing SQLModel definitions and Alembic migrations. Extend it as the schema for later milestones is designed.

### 4.1 Source records

Use source parent tables `articles`, `tags`, and `verse_explanations` as each resource is introduced. IOQS is the sole upstream. Store a local primary key and a separate stable upstream identity, unique within its resource table. Use a consistent local primary-key type across the source tables and chunk references.

The local PostgreSQL article mirror is the application's source of truth for article data. Store the integer IOQS article `id` as `articles.upstream_id` (`bigint`). Mirror upstream article fields, including the original `description` HTML, lifecycle timestamps, and `enabled`. Store `seq`, `series`, and `parent` as upstream series metadata for now. Omit `lang_id` and `file` from the article mirror. Preserve the original HTML in `description` and store the full sanitized HTML for the current version in nullable `articles.cleaned_html`. Attach an internal citation URL through the application route.

Keep the original title or reference, raw and cleaned HTML, source timestamps, local `last_ingestion_time`, indexing state and active generation on each source parent. Use the shared jobs, job items, generations, chunks, embedding models and vectors. Extend the ERD with each resource’s reviewed migration. Preserve existing article data and historical IDs.

### 4.2 Chunks, model registry, and vectors

| Table | Responsibility and required data |
| --- | --- |
| `document_chunks` | Readable passages with a stable chunk ID, `source_type`, local `source_id`, generation ID, chunk index, source version timestamp, and section or offsets when available. Keep content-hash metadata where the source synchronization strategy uses it. |
| `embedding_models` | Registry of embedding configurations, each with provider, model name, dimensions, version, and configuration. Record the query and document input conventions and input-format version as part of the configuration. |
| `chunk_embeddings` | pgvector values linked to a chunk and a registered model configuration. A chunk can have one vector for each of multiple configurations. Prevent duplicate vectors for the same chunk and configuration. |

A chunk belongs to one source parent, and a source can have multiple chunks. Use `article`, `tag`, or `verse_explanation` for `source_type`. The shared source reference identifies a parent in the corresponding table. An ordinary foreign key cannot enforce this relationship across several tables. The ingestion service must validate parent existence and enforce source deletion and chunk cleanup. Keep external IDs on the parent records.

Store generation status and expected and persisted chunk counts. Enforce uniqueness on `(source_type, source_id, generation_id, chunk_index)`. Resolve current title and URL through the parent. Preserve generation metadata for historical citations, including when first-release article replacement removes old chunk bodies. Signal when an original source changed or was deleted and the historical passage is unavailable.

### 4.3 Database-driven embedding configuration

PostgreSQL `embedding_models` is authoritative for embedding behavior. Settings select one row by unique `configuration_key` through `APP_ACTIVE_EMBEDDING_MODEL` (default `openai-large-v1`). The numeric registry ID identifies stored vectors. Retain the existing full-configuration uniqueness constraint. Allow null keys for historical or unselectable rows. Treat registered configurations as immutable.

Alembic manages the registry schema only. After migrating to head, run `python -m src.core.seeders.system` to insert missing system rows in one transaction. Preserve exact matches and fail on conflicts. Never assign numeric IDs or update registered configurations. Add new versions under new keys. Block downgrade across the registry revision while any key is populated. Preserve the original plain-text seed and its vectors. Use provider `openai`, model `text-embedding-3-large`, dimensions `3072`, version `1` and this JSONB configuration.

```json
{
  "encoding": "cl100k_base",
  "max_input_tokens": 8192,
  "input_format_version": "v1"
}
```

Format `v1` uses the article title, optional section and readable content from `build_embedding_input()` for documents and plain query text for retrieval. Reject missing or unsupported configurations before processing. Credentials, active selector, request batch size, concurrency, timeout, chunk size and overlap belong in settings. Leave chunking versions deferred.

[Article embedding](../src/articles/services/embedding.py) selects article work. [Shared embedding](../src/ingestion/services/embedding.py) checks cached vectors, rebuilds uncached inputs and dispatches bounded batches after releasing database locks. [Vector storage](../src/articles/services/vector_storage.py) checks ownership and saves results. [Generation activation](../src/articles/services/generation_activation.py) locks the article and checks freshness before [shared generation checks](../src/ingestion/services/generations.py) verify ownership, complete citation coverage, sections, token counts and vectors. Publication and the item outcome commit together.

Resolve the selector once per job requiring chunking or embedding, persist the registry ID for recovery and retain an immutable snapshot including its row ID. End the lookup transaction before provider calls. Share one explicitly closed client only during embedding, including on failure and cancellation. Never globally cache async HTTP clients. Cache tokenizers by registry encoding. Use the selected encoding for splitting, overlap and complete input counts. Enforce both model and operational limits, provider aggregate limits and returned vector count, dimensions and finite values. Publish under the captured ID. Sync-only execution bypasses indexing. Diagnostics use the same registry metadata without provider credentials or embedding calls.

Resolve the same compatible configuration for query embedding and filter search by that exact registry ID. Backfill a new row and validate coverage and search compatibility before switching the selector. Preserve historical rows and prevent mixed-configuration search even for matching dimensions.

#### Initial storage and search

Store embeddings in the ERD's variable-length `vector` column and validate each vector against the dimensions of its registered configuration. Search only vectors linked to the configuration used for the query. Verify storage and the chosen search strategy in PostgreSQL. [OpenAI embeddings guide](https://developers.openai.com/api/docs/guides/embeddings)

Model, input-format, and chunking changes require compatible vectors and indexes even when dimensions match. The first release uses one chunking configuration. Defer stored chunking versions and version-driven article rebuilds until after the first release.

### Preparing for reuse across content resources

Step 13 generalizes the article flow before enabling another resource. Use a small typed resource handler (`Protocol`) to map each API record to one fixed input carrying source type, upstream ID, display title, nullable HTML, timestamps and resource metadata. After mirroring, carry the local source ID separately. Pass typed values to shared operations and use a [common evidence result](#multi-resource-retrieval). Keep field mapping, persistence operations, lifecycle policy, embedding context, attribution and display fields in resource handlers.

| Area | Logic to keep reusable | Decisions owned by each resource |
| --- | --- | --- |
| Cleaning and optional AI formatting | Sanitization, text preservation checks, output validation and fallback | Input fields, allowed structure, heading rules, prompt, protected text and eligibility |
| Passage extraction and chunking | Text traversal, offsets, token counting, splitting, overlap and complete-input budget checks | Section boundaries, title or verse context, attribution and embedding prefix |
| Embeddings and indexing | Batching, vector validation, generation completeness and retry coordination | Source loading, version comparison, lifecycle, publication guards and cleanup |
| Diagnostics, retrieval and citations | Validation checks, ranking, compatible vector lookup and result assembly | Access rules, source labels, filters, citation URLs, templates and attribution |

- Pass text, explicit metadata and the settings an operation needs into processing functions. Keep ORM rows, sessions, job state and HTTP clients at the service or repository boundary. Keep provider calls separate from formatting and validation.
- For example, the chunker can count the complete input using a supplied prefix builder. Keep the Arabic article label and title rules in the article builder. A verse explanation may need a verse reference and provider instead. Never require another resource to fabricate an article title or article ID.
- Preserve resource type and local identity across processing boundaries. Distinguish upstream IDs from local IDs. Scope shared lookups, locks, cache keys, retries and writes by resource so equal numeric IDs cannot interfere. Keep version and attribution metadata available for publication and citations.
- Exercise reusable text operations with small in-memory inputs. Test article rules separately through the article service. When extracting shared code, preserve existing article behavior with regression tests and add tests for overlapping identities and distinct resource policies.


## 5. Content cleaning and chunking

[Preparation](../src/articles/services/preparation.py) processes PENDING articles through the [shared cleaner](../src/ingestion/services/cleaning.py) with the article allowlist. [Chunk processing](../src/articles/services/chunk_processing.py) reads CLEANED articles, passes the resource type and both IDs to [passage extraction](../src/ingestion/services/passages.py), calls the [article chunker](../src/articles/services/chunking.py) and stores inactive generations. Both phases use `load_article_for_indexing()` to recheck the snapshot and expected status before processing.

Sanitize article HTML with `nh3`. Parse the sanitized fragment with BeautifulSoup (`beautifulsoup4` using `lxml`) for classification and passage extraction. Keep the sanitizer output intact for citations. For initial classification, require at least one Unicode letter or number in a text node. Treat punctuation-only placeholders as non-indexable.

Represent readable passages as `langchain-core` Documents with source identity and location metadata. Use `langchain-text-splitters` within the article chunking service and `langchain-openai` behind the embedding adapter. Verify token limits on the final embedding input, including prefixes. Keep snapshot validation, generation publication, PostgreSQL storage and ingestion reporting in the existing application services and repositories.

1. Use the article's `description` as the original HTML. Clean it to remove styling and unrelated HTML attributes. Preserve meaningful document structure such as headings and paragraphs and remove executable content and unsafe attributes before serving cleaned HTML.
2. Store the full cleaned HTML in `articles.cleaned_html`. Leave it null until sanitized content for the current version is available. Clear any previous value when saving a qualifying source update, then write the replacement only if the source version is still current. Derive readable passage text and normalized search input separately. Preserve readable Arabic text for context and citations.
3. Keep empty descriptions and placeholders such as `---` in the mirror. Record that the article has no indexable content and skip embedding it. Reconsider it on a later qualifying update.
4. Split article bodies, tag descriptions, and verse explanations at paragraph or section boundaries within configurable token limits and overlap. Default articles to a 640-token maximum per complete embedding input (`APP_CHUNK_SIZE_TOKENS`) and a 64-token maximum overlap (`APP_CHUNK_OVERLAP_TOKENS`). Count title and heading prefixes toward the maximum. Keep each article paragraph intact, including lines separated by `<br>`. Split it only when its own prefixed input exceeds the budget. Overlap may repeat a contiguous suffix of complete passages within the same section when both token limits allow it. Exclude oversized paragraph fragments and use zero overlap if the last passage cannot fit. See the [sample experiment](chunking_experiment.md). Retain the readable passage and its location independently from normalized and prefixed embedding input.
5. Process changed articles as a whole. Within-source chunk reuse is optional in later implementations. Use bounded embedding batches and concurrency.

[Direct public passage citations](step_10/step_10_spec.md#article-reading-and-citations) can display an exact saved chunk before embedding when its generation is BUILDING and no generation is active. Retrieval still requires an active complete generation.

Manual index maintenance on the private jobs list and Actions screen requires exact `RESET` confirmation. Both protected actions hold the admission lock and reject queued or running article jobs. Atomically remove article vectors and chunks, retire building and complete article generations and clear active references. Preserve original HTML, timestamps, deleted state, historical evidence, other resource types and model registrations. Reset chunks preserves cleaned HTML and rewinds indexed and chunked live rows to CLEANED. Reset cleaned HTML clears the sanitized copy and moves all live rows to PENDING, including skipped ones. Neither starts work. See [operating instructions](../commands.md#article-index-maintenance).

The [shared chunker](../src/ingestion/services/chunking.py) receives [resource rules](../src/ingestion/services/chunk_rules.py) for headings and complete embedding inputs. It calls [passage splitting](../src/ingestion/services/passage_splitting.py) to group passages by heading and split oversized text. It then [assembles ranges](../src/ingestion/services/chunk_ranges.py) within each section and validates the resulting chunks.

Use one deterministic [`build_embedding_input()`](../src/articles/services/tokenization.py) for indexing and diagnostics. Keep embedding inputs transient. For persisted chunks reconstruct the input from parent title, section and content. Label reconstructions as using current settings. Historical equality requires unchanged data and processing rules.

### Read-only article dashboard

This additional feature sits outside the numbered plan. Every [article route](../src/articles/routes/dashboard.py), including HTMX fragments, requires the administrator session and returns private content with no-store caching. The dashboard reads PostgreSQL without initiating ingestion, fetching IOQS data or submitting embeddings. Use the shared English LTR shell and isolate Arabic content as described under [HTML pages](#html-pages-and-feature-ownership).

- `GET /diagnostics/articles` includes all indexing and deletion states, sorted by descending local ID, 20 per page. Search partial titles or exact local and upstream IDs. Filter by indexing status, soft deletion and active generation. The mirrored enabled field appears only in details. Filtered totals include all matching pages and count chunks and embeddings across retained generations. Search resets pagination. HTMX links and full-page restoration preserve the list URL.
- `GET /diagnostics/articles/{article_id:int}` uses the local ID. Open Overview first and retain the header while switching among Overview, Original HTML, Cleaned HTML, Passages, Generations and Ingestion history. Load heavy panels on demand.
- Compare both HTML versions with independent sanitized previews and escaped, highlighted source, line numbers, wrapping and exact copying. Strip executable markup, framework directives and automatic resource loads. Scope reading styles to the preview. Show lengths, signed change and percentage reduction when defined. Recalculate passages from current cleaned HTML with production extraction, including text, element, section and end-exclusive offsets. These are not historical snapshots.
- Select a generation before loading ordered chunks. Paginate builds and chunks independently. Show active state, lifecycle, source timestamps, model pin, expected and stored counts, chunk offsets, tokens and citation fields. Group model metadata under each chunk and fetch a single vector only on expansion. Check the article resource and ownership chain through generation, chunk and model.
- Chunk content and reconstructed embedding input are plain text with Preview and Raw text modes. Rebuild input locally from the current title, section and stored content using the pinned configuration, production formatter and tokenizer. Show the prefix, encoding, format, token limit, content and input counts, stored count and agreement. Copy the exact input. Explain unsupported pins and uncertain historical titles. The original request is not stored. The image caches the supported tokenizer at build time.
- Match history by article resource on both job and item, local ID and upstream ID. Page by descending job creation time and ID. Keep historical titles, actions, failures, missing and local-only observations, incompatible builds and timestamps separate from current article state.

The [manual development seeder](../commands.md#one-time-article-demo) stores a real source with two synthetic processing histories atomically. It refuses identity conflicts and active article ingestion. Never invoke it on startup. Use pytest, HTTPX, Jinja rendering, disposable PostgreSQL, controlled upstream responses and synthetic vectors for dashboard regression tests. Leave browser interaction checks to manual review.

### 5.1 IOQS article diagnostics

For deferred editorial validation, verify a nonempty local mirror before the corpus audit. Diagnostics read the original descriptions and require no prior indexing. Provide the same read-only validation tools locally and in production for ongoing editorial work. Require authenticated IOQS team access on every tunneled or production page and API request. Deny access by default. Use encrypted transport through to the origin for credentials and drafts. Keep diagnostics inaccessible to anonymous MCP callers.

Run the production cleaning, classification, passage extraction, chunking and embedding input construction functions through one shared service. For mirrored articles read the original PostgreSQL `articles.description`. Use the mirrored article name for the title. For drafts use submitted HTML and an optional title. Omit the title prefix when blank. Preload the tokenizer for offline use. Make no IOQS or OpenAI requests. Leave articles, indexing state, generations, embeddings and ingestion history unchanged.

- `POST /diagnostics/articles/validate` scans every locally mirrored article in bounded batches. Continue after individual errors. Return elapsed time, total examined, passed, expected skips, failed and warnings. Count each article once across passed, skipped and failed. Report warnings separately. Include aggregate chunk counts, failed checks and links to detailed article results. Identify affected upstream IDs, stages and safe error categories without raw payloads or tracebacks.
- `GET /diagnostics/articles/{upstream_id}/validate` returns JSON by default or HTTP 404 for an unknown ID. Include the outcome, warnings, original and cleaned lengths, indexability, passage and heading counts, and ordered passages with text, element type, section and offsets. Show which stage failed and retain any available earlier results.

- `GET /diagnostics/articles/preview` opens an English LTR dashboard page with an optional title, a large multiline HTML field, a validation button and a clear button. Explain that validation does not publish or update an article.
- `POST /diagnostics/articles/preview` accepts a full article HTML fragment without an upstream ID. Return the comparison and validation findings on the same page. Keep the input editable for correction and resubmission. Show expected skips, actionable errors and warnings. Process drafts in memory only. Keep draft titles, HTML, chunk text and embedding inputs out of URLs, logs and persistent storage. Disable response caching, protect form submissions against CSRF, bound input size and request rates, and explain rejected submissions without silently truncating HTML.

For both draft results and the single-article GET with `Accept: text/html`, render a Jinja2 comparison page with escaped original HTML source, sanitized rendered HTML and numbered passages side by side. Render Arabic content RTL, show offsets and diagnostics, and make failures visible. Never render raw source or failed sanitization output as trusted markup. Escape passage text, textarea contents and all other untrusted values. Prevent scripts and external resource loads in the preview.

#### Full diagnostics for drafts and existing IOQS articles

Apply the same diagnostic requirements to `/diagnostics/articles/preview` and `GET /diagnostics/articles/{upstream_id}/validate`. Identify the upstream ID on existing-article results. Return the complete diagnostic record in both JSON and HTML, including structured HTML differences and exception details. Use the same findings for both representations.

Show an Arabic summary of the outcome and recommended edits first, followed by the complete processing details on the same page. Make the same details available in production. Do not truncate findings or require server log access.

- List every stage in execution order with its internal function, library and version, relevant settings, duration, outcome and reason. Distinguish passed, warning, failed, skipped and never reached. Retain completed results if a later stage fails.
- Show the full escaped source before and after sanitization alongside the rendered preview. Highlight additions, removals and rewrites. Explain which tags or attributes changed, which rules applied, and whether their text survived. Show the classification decision and its evidence.
- Show every extracted passage with its text, element type, heading, index and offsets. Display the reconstructed readable text and each offset check. Label readable-text offsets separately from HTML source positions.
- For each finding, give severity, the triggering rule, observed and expected values, the affected source excerpt and location when known, effect on extraction, and a concrete correction or explanation that no action is needed. Identify uncertain locations explicitly.
- For exceptions, show the failing operation, exception type, message, cause chain and application traceback with function names, project-relative paths and line numbers. Keep credentials, runtime secrets, frame locals and unrelated request data out of the response. Escape all diagnostic text.

#### Chunk diagnostics

For mirrored articles and drafts, return an ordered `chunks` array and render every chunk on the English comparison page with RTL Arabic content. Both representations must include all nine `ArticleChunk` fields without truncation.

`chunk_index`, `content`, `embedding_input`, `token_count`, `section`, `start_offset`, `end_offset`, `source_id`, `upstream_id`.

Use null for absent sections and draft IDs in diagnostic responses. Show missing values explicitly in HTML. Display escaped `content` and `embedding_input` side by side and highlight the added prefix without altering either string.

Recompute `content_token_count` and `token_count` (the complete embedding input including prefixes) with the production tokenizer. Show `chunk_size_tokens`, `offset_valid` and `token_limit_valid`. Verify the zero-based, end-exclusive readable-text slice equals `content` and the final token count fits the budget. Flag mismatches, overflows and missing chunks for indexable articles. Preserve earlier results on failure. Expected skips return zero chunks.

Treat empty and placeholder descriptions as expected skips. Flag exceptions, unsafe markup surviving sanitization, lost meaningful text, traversal-induced duplication, missing passages for indexable content and offsets that fail to reproduce their passage. Compare text in order while accounting for intentional removal and whitespace normalization. Preserve legitimate repetitions. Warn on absent headings, unusually long passages and unusually high markup reduction. Document warning thresholds when implementing the checks.

#### Failure review by phase

Map every failure path to its phase, stage, scope, evidence, reviewer action and test. Extend this matrix as new failure paths appear.

| Phase | Required coverage includes |
| --- | --- |
| SYNCHRONIZE | IOQS access, transport, invalid responses or records, pagination, inventory gaps, mirror writes and finalization |
| PREPARE | Loading, parsing, sanitization, classification, content integrity and persistence |
| CHUNK | Model configuration, passage extraction, tokenization, limits, section boundaries, offsets, coverage and generation storage |
| EMBED | Configuration, incompatible builds, provider requests, invalid or missing vectors, storage, stale sources and publication |

Deferred editorial diagnostics cover reproducible editorial findings on drafts and mirrored articles. Prioritize blocking PREPARE failures. Show escaped offending HTML with nearby context when identifiable, the last successful stage, what stopped, downstream work blocked and suggested corrections. Allow immediate draft revalidation. Successful repair alone is not a failure. Steps 9–10 cover recorded ingestion failures under [job monitoring](#background-job-monitoring). Separate historical evidence from current previews.

For editorial diagnostics, show counts by phase and reason, failures-only filtering, upstream ID search, grouped recurring causes and next/previous navigation retaining filters. Separate job, batch and article failures from expected skips, warnings and unrequested phases. Show available IDs, time, attempt, failed operation, safe reason, expected versus observed result, impact, responsible team and next action. Mark missing evidence explicitly. Provide a copyable IOQS summary with upstream ID and actionable source findings only. Exclude internal traces, credentials, raw payloads and private drafts from the summary.

## 6. Synchronization and background processing

### 6.1 Scheduling, jobs, and recovery

Use one Dramatiq queue, `ingestion`, for articles, tags and verse explanations. Each process uses `get_ingestion_broker()` to reuse its Redis broker. The actor name selects the resource handler. Every worker consuming this queue must register all enabled actors. Share worker startup, actor registration, resource-scoped claims and cleanup across articles, future tags and verse explanations. Keep processing in resource-specific handlers. Enable only the article actor in Step 9. The actor name is `ingest_article`.

| Task | Fixed source type | Delivery |
| --- | --- | --- |
| Synchronize and index articles | `article` | Current milestone, worker in Step 9 |
| Synchronize and index tags | `tag` | Step 14 |
| Synchronize and index verse explanations | `verse_explanation` | Step 15 |

Each task owns a single resource from enqueue through synchronization and optional indexing. A fresh run creates one job for that resource. Delivery recovery reuses its job ID. A failed job requires a new ID through manual replacement. Reject a job whose source type differs from the task before processing. Running all three creates three jobs with independent checkpoints, coverage, claims, failures and reports. A failure in one cannot change another's progress or authorize deletion for another resource.

After admission, return HTTP 202 on confirmed publication. On a broker error return HTTP 503 with `detail.job_id` and `detail.dispatch_outcome`. Report explicit Redis access denial as `rejected` and uncertain delivery as `unconfirmed`. These describe the publication attempt only. Preserve the job ID for recovery. If outcome persistence fails after admission, preserve the broker result and original job ID in the HTTP response. Log the recording failure without republishing. A missing recorded result remains unknown. Queue age alone does not establish message loss.

Use thin task entry points around the [shared scanning workflow](#shared-scanning-for-later-resources) and resource-specific handlers. Submit one resource and one ingestion mode at a time. Allow at most one queued or running job per resource. Other resources may queue while the single worker processes one job at a time. Scope admission, recovery, cancellation, replacement and reset checks to the selected resource. Keep manual triggers through Step 15.

Recurring scans via APScheduler remain deferred. Dramatiq consumes manually submitted work through Redis. Configure durable delivery and acknowledgements. Disable automatic execution retries on the ingestion actor. PostgreSQL is the recovery authority. Unstarted queued jobs must be recoverable from durable application state.

Keep exclusive admission per resource. Atomically claim the named job for that resource with one PostgreSQL UPDATE matching QUEUED, attempts=0 and absent start, finish and cancellation timestamps. Set RUNNING, started_at and attempts=1 together. Only the worker receiving the returned row may execute after commit. A zero-row result ends delivery without work. Never reopen a started ID. Keep admission locking short and use existing job rows throughout execution.

Record durable progress only after the corresponding record changes or retryable work are persisted. Repeated delivery must not duplicate source records or expose duplicate chunks. Track scan completeness independently of individual article indexing outcomes so only a successful full scan can trigger automatic deletion of absent articles.

[Job admission and claims](../src/ingestion/services/jobs.py) establish the job identity. The [article routes](../src/ingestion/routes/articles.py) handle admission and publication. The [job control routes](../src/ingestion/routes/job_control.py) share the same management guard and pass cancellation and repair requests to the [job control service](../src/ingestion/services/job_control.py). The [publication service](../src/ingestion/services/publication.py) publishes committed attempts for new, replacement and recovered jobs through [Redis dispatch](../src/ingestion/services/dispatch.py). [Delivery tracking](../src/ingestion/services/delivery.py) records outcomes and recovery reservations in PostgreSQL. During execution, [job lifecycle](../src/ingestion/services/job_lifecycle.py) handles phase checks, cancellation and terminal outcomes. [Embedding configuration](../src/ingestion/services/embedding_configuration.py) owns the model pin and incompatible generation reports.

#### Background task timing

[Settings](../src/core/config/settings.py) owns all background timing defaults. Use the same settings for API checks, locked rechecks, worker execution and dashboard indicators. Configure positive whole seconds in the environment or `.env`. Restart affected processes after editing. Compose passes overrides to the API. Supply the same overrides to the worker when it is added.

| Environment variable | Default seconds | Purpose |
| --- | ---: | --- |
| `APP_INGESTION_RECOVERY_GRACE_SECONDS` | 60 | Earliest queued recovery, measured from creation |
| `APP_INGESTION_RECOVERY_COOLDOWN_SECONDS` | 60 | Minimum interval between accepted manual recoveries |
| `APP_INGESTION_DASHBOARD_POLL_SECONDS` | 30 | Active job detail polling interval |

Queued recovery uses both the configured grace period and cooldown. Worker and dashboard behavior will use their settings as those features are implemented. Existing IOQS, embedding and Redis timeouts remain separate.

#### Manual article job recovery

In Step 9, an operator initiates recovery through `POST /ingestion/articles/jobs/{job_id}/recover` in development or production. The job detail page calls this same endpoint. Validate management access and any required CSRF token before looking up the job. Recover the named article job with its saved mode and checkpoints. Do not create a new job, accept a replacement mode or select another job when the requested ID is ineligible.

Recheck eligibility under a PostgreSQL lock. An unstarted QUEUED job becomes eligible at the configured grace boundary (default 60 seconds after creation). Allow unlimited manual delivery recoveries with the configured cooldown between accepted requests per job (default 60 seconds). Atomically record the request before publication. Keep dispatch attempts, latest dispatch time and outcome, recovery count and last recovery time on the job per the [ERD](erd.dbml). A rejected request does not consume the cooldown. A failed publication after acceptance does. Ignore late publication results for superseded attempts. Keep detailed transient events in Redis.

Reject started jobs, pending cancellation and terminal jobs. Delivery alone never counts. Use authenticated `POST /ingestion/articles/jobs/{job_id}/replace` for FAILED article jobs. Reject bodies or query parameters with 422 and missing, unrelated, non-failed or busy targets with 409. Read the saved mode server-side. Use normal exclusive admission with the current page size, initial phase and fresh counters. Preserve the old job and its items. Publish only the new ID and return it on confirmation (202) or dispatch failure (503). Recover delivery against the new ID.

#### Worker execution and cancellation

Use one worker process and one execution thread. Bound external calls. In each worker write transaction lock and verify the job ID, resource, RUNNING status and expected phase. Reject stale results. Check cancellation at existing safe boundaries between pages, articles, batches and phases. Finish the current atomic operation first. Use normal Dramatiq shutdown and a Compose stop grace period without custom signal handlers. After forced termination, confirm the worker has stopped before manual repair.

Dramatiq delivers only the job ID to `ingest_article()`. The worker calls `process_delivery()`, then `handle_delivery()`. Only a successful, committed claim reaches `execute_ingestion()` with the existing job ID and saved mode. Duplicate deliveries return without running phases.

The shared coordinator selects and sequences phases, checks cancellation and coordinates job outcomes. Resource handlers own upstream mapping, synchronization, candidate selection, source identity, citation metadata and persistence. Step 9 uses the existing article phase functions and preserves their transaction boundaries and model pinning. Only articles are enabled through Step 13.

In Step 13, extract common HTML cleaning, classification, passage extraction, token-aware chunking, embedding and vector validation incrementally. Map each resource’s HTML and context into shared functions while retaining resource-specific identifiers and embedding context. Verify existing article results before switching to each shared helper.

Abandoned RUNNING jobs block admission. The [repair procedure](../commands.md#repair-an-abandoned-job) uses authenticated `POST /ingestion/articles/jobs/{job_id}/repair`. The running card on the jobs list and Postman submit `{"worker_stopped":true}`. The confirmation button is the operator’s attestation. Only a strict JSON true is accepted. Return 422 for invalid confirmation, 409 for absent, unrelated or ineligible jobs, and 200 with the committed job ID and terminal status on success. Stop the worker and confirm termination before manual repair. Elapsed time alone is insufficient. Lock and recheck the named RUNNING article job. Preserve committed work and history. Honor pending cancellation as CANCELLED, otherwise set FAILED. Record terminal timestamps. Repair never publishes. Restart the worker and separately confirm replacement of a failed job using /replace.

Each job gets one normal execution. On the first job-level error, including authentication or configuration failure, the owning worker records FAILED and finished_at immediately. Preserve committed work. Never schedule another execution of a failed job. Only an explicit operator replacement starts a new job in its saved mode. Record individual preparation, chunking and embedding failures and continue other articles. Cancellation and shutdown are control events. Interrupted scans and inventory safety failures require fresh jobs.

Protect `POST /ingestion/articles/jobs/{job_id}/cancel` with the same management access and conditional CSRF checks as recovery. Accept only the path ID. Reject bodies and query parameters with 422 and missing, unrelated or ineligible jobs with 409. Return 202 with the job ID and committed status. Repeated requests while running preserve the first request time. Record cancellation_requested_at under lock. Cancel queued work immediately. For running work finish the current atomic operation and cancel at the next safe checkpoint. Prevent subsequent claims. Set CANCELLED, cancelled_at and finished_at together, retaining committed work. Ignore late deliveries and never rewrite a terminal outcome.

Dashboard refreshes only observe state. No startup sweep or periodic recovery process runs in Step 9. Duplicate deliveries must never restart failed jobs. Deferred scheduling work includes a lightweight periodic monitor that discovers only eligible unstarted queued jobs and uses the same recovery service. Keep manual recovery available. The monitor must never reopen or replace FAILED jobs. Reconsider execution retries at scheduling time only by explicit decision.

#### Background job monitoring

Step 9 delivers private job views and actions under [administrator sessions](#administrator-sessions-and-public-access). Protect all three GET routes. Expose only allowlisted operational fields and sanitized failure categories. Keep editorial diagnostics separate and all diagnostics off public MCP routes.

| Route | Result |
| --- | --- |
| `/diagnostics/actions` | Session-only shortcuts for starting ingestion, logging out and both index resets in the Danger zone. Keep the original jobs and header controls. |
| `/diagnostics/ingestion/jobs` | Job list with resource, mode, status and timestamps |
| `/diagnostics/ingestion/jobs/{job_id}` | HTML job detail with recorded phase and committed progress |
| `/diagnostics/ingestion/jobs/{job_id}/progress` | HTMX fragment for that job |

List 20 jobs per page ordered by descending creation time and ID. Clamp page numbers to available history. Show queued or running article work independently of pagination and disable starting while it exists. Count failed items by job and resource. Show UTC timestamps and elapsed execution time only when supported. Refresh manually on the same page without polling.

Select exactly one radio card with no default. Display Sync, Prepare, Chunk, Embed and Full while preserving the [JSON modes](../commands.md#start-from-the-dashboard). Use the ordered `resolve_phases()` plan for phase highlighting and dynamic confirmation. Highlighting does not select additional cards. Show expected results, skipped operations and external provider use. Let the administrator change mode or cancel before submission. After the result, **Refresh jobs** returns to the newest page. Never automatically repeat an uncertain request.

On the job detail page, show recovery and cancellation eligibility with reasons, and offer separate same-mode replacement for FAILED jobs. Use one protected repair action for abandoned RUNNING jobs after confirmed worker termination.

Reuse the management JSON endpoints with minimal JavaScript for CSRF and response handling. Start, replacement, recovery, cancellation and repair each require a reusable confirmation dialog showing the target job or mode. Use the current session and CSRF protection for same-origin POST requests. Do not prompt for credentials in action dialogs. Keep dialogs outside polling fragments, prevent duplicate submission, handle errors safely. Show a sanitized result, then reload or redirect to the relevant job page. Preserve the saved job ID on unconfirmed publication. Recheck eligibility server-side.

Use only committed data from existing PostgreSQL records for all progress reporting. Add no monitoring columns or tables. Redis supports broker delivery, sessions and login throttling. A RUNNING row cannot establish worker availability. Check Docker Compose separately when investigating a process.

Show job ID, resource, mode, status, phase, model pin, execution attempts, dispatch count and last outcome, recovery count, inventory completion, queue wait and elapsed time where supported. Build a timeline from creation, latest dispatch, latest recovery, start, cancellation request, cancellation and finish timestamps when present. Label refresh time separately. Never reconstruct prior events from counters.

Show all four phases and mark unrequested phases inapplicable. For scans show committed pages (`next_page - 1`), next page, page size, expected total and observed upstream coverage. Count job items by mirror action, missing and local-only flags separately. Show available snapshot dates and incompatible generation references where safe. Include passage, chunk and vector counts when attributable. Label current article data separately from historical job results. Show completed and remaining work only with reliable counts.

Separate job failure from item failures. Count failed items independently of mirror actions. Show exact counts and percentages only with reliable totals. Omit an overall percentage without reliable phase weights. Paginate failures, filter by failed phase and search by upstream ID. Leave content investigation to editorial diagnostics. Show safe titles, identifiers, recorded milestones and applicable next actions. Mark unsupported reasons, durations, active operations and counts unknown. Escape text and exclude private content, raw payloads and credentials.

Load detail immediately. Poll only QUEUED and RUNNING job details with HTMX every 30 seconds by default, configured through `APP_INGESTION_DASHBOARD_POLL_SECONDS`. Avoid overlapping requests. Stop on session expiry or after rendering a terminal result. Refresh the list manually or after actions.

### 6.2 First-release article scan

The [article repository](../src/articles/repositories/articles.py) provides inventory snapshots, lookups and locks. The [indexing repository](../src/articles/repositories/indexing.py) selects candidates for preparation and chunking. The [generation repository](../src/articles/repositories/generations.py) reads ordered chunks, retires derived content and identifies builds incompatible with the pinned embedding model.

Perform an initial inventory to populate the mirror, then run scans that insert new records and update eligible records and their chunks. Use path pagination with durable progress. Classify each observed article by upstream identity and lifecycle state.

| Case | Required behavior |
| --- | --- |
| New article | Insert the mirrored record and set `last_ingestion_time` to the current time. If it has indexable content and is live, produce cleaned HTML, chunks, and embeddings. |
| Existing live article with a newer qualifying update | Treat the article as changed when upstream `updated_at` is later than the article's local `last_ingestion_time`. Update its mirror and stamp `last_ingestion_time` at the local write. Rebuild its cleaned content and chunks. |
| Existing live article without a qualifying update | Leave its current content and chunks in place. Resume unfinished processing from the stored milestone independently of the timestamp comparison. |
| Explicit soft deletion | Apply upstream `deleted_at` as a local soft deletion, exclude the source from retrieval immediately, and retire its chunks. Ignore `enabled` when determining eligibility. |
| Soft-deleted article reappears with explicit `deleted_at: null` | Restore the existing row for the same `upstream_id` automatically. Refresh the mirror, clear `deleted_at`, stamp `last_ingestion_time`, and set indexing to `pending` in one transaction. Restoration bypasses the routine timestamp cutoff even when `updated_at` is unchanged or null. Ignore `enabled`. |
| Article absent from the listing | Automatically hard-delete the local article when a full scan validates its absence and the locked local snapshot still matches. Treat partial scans, timeouts, errors, and filtered inventories as insufficient evidence. |

Use the per-article local timestamp cutoff for routine article content changes. The first release omits content hashing for this check. A change made upstream between fetch and local write can go undetected if its `updated_at` precedes the local write time. This limitation is accepted for the first release.

For each qualifying replacement, delete the old chunks before generating and inserting the replacement chunks and embeddings. The affected article can be unavailable in retrieval while its chunks are rebuilding or after a failed build. Persist the pending indexing state with the mirror write so an interrupted worker leaves retryable work. Retry unfinished work from its last durable milestone regardless of timestamps. Expose job-level failures immediately. Validate parent identity, lifecycle, source version, chunk completeness, and embedding compatibility before making a completed replacement searchable. Reject stale worker results that would overwrite newer content or resurrect a deleted article. Only a fresh scan observation can restore an article. Reject delayed work from before deletion, even if the upstream timestamp matches. On restoration, keep the previous generation retired, clear the active generation and cleaned HTML, then sanitize the current content and generate fresh chunks and embeddings. Return the article to retrieval only after the new generation is complete and active. Empty or placeholder content remains skipped. A retrieval snapshot uses only one complete searchable generation per source.

Invalidate or revalidate affected cached answers when article content or lifecycle changes. Preserve historical citation metadata according to [Chunks, model registry, and vectors](#42-chunks-model-registry-and-vectors).

### 6.3 Later resource synchronization

#### Shared scanning for later resources

The [article adapter](../src/articles/services/synchronization.py) supplies typed mapping, inventory loading, writes and missing-record handling to the [shared scanner](../src/ingestion/services/synchronization.py). Use the [IOQS paginator](../src/ingestion/services/pagination.py) only for resources with equivalent page and ID guarantees. The [page transaction](../src/ingestion/services/mirroring.py) commits observations with the next checkpoint. [Reconciliation](../src/ingestion/services/reconciliation.py) checks coverage and cancellation before calling the resource's deletion operation. [Saved job and item reads](../src/ingestion/repositories/job_items.py) reconstruct the report from committed data. The [article report](../src/articles/services/scan_reports.py) retains article IDs, titles and missing snapshots.

The [inventory lock](../src/ingestion/repositories/jobs.py) uses PostgreSQL transaction keys (51001, 1) for articles, (51001, 2) for tags and (51001, 3) for verse explanations. Keep the deployed article key stable. A reset and a new job for the same resource serialize on that key. Only article routes and the article actor are enabled in Step 13. New resource routes and actors must supply their own resource type to job operations.

Keep response parsing, inventory snapshots, field mapping, lifecycle decisions and missing-record handling in each resource handler. Scope locks and identities by resource type so overlapping upstream IDs stay independent. Test the existing article handler against the shared scanner before adding the next handler. Cover partial scans, replay, rollback, overlapping IDs and resource-specific deletion rules.

Use the article lifecycle for tags and Ayat with these input rules.

- Fail synchronization on a null, missing or invalid `updated_at`. Preserve committed pages and prevent missing-record deletion for that scan. Article timestamp handling stays unchanged.
- Insert new records. For existing records, apply routine changes only when upstream `updated_at` is later than the row’s local `last_ingestion_time`. Stamp local write time on insert or qualifying update. Resume unfinished processing independently. The [article cutoff limitation](#62-first-release-article-scan) applies to both resources.
- On replacement, immediately invalidate the previous cleaned content and remove obsolete chunks and vectors. Rebuild through the existing phases. Mirror null or empty bodies, mark them skipped and exclude them from retrieval. Never embed the title alone. Use the same cleaning, chunking and embedding settings, including the 640-token limit and 64-token overlap defaults.
- Neither new listing exposed `deleted_at`. Automatically hard-delete missing records only after a validated, complete, nonempty inventory for that resource and the existing locked snapshot checks. Preserve historical evidence. Partial, failed and zero-total scans cannot authorize deletion. A consistently filtered listing can still look complete, as described in the [inventory caveat](data_api_ssot.md#ingestion-implications).

#### Dashboard across resources

Provide separate Articles, Tags and Ayat navigation entries as each becomes available. Share list and detail components for metadata, status, sanitized comparisons, passages, builds, chunks, embeddings and job history. Render only applicable fields. Keep existing article routes, authentication, CSRF and safe previews. On Jobs and Actions show active work per resource. Both reset actions require exactly one selected resource and literal `RESET`. Reject a reset during active work for that resource and preserve all other resources.

### 6.4 Article ingestion reports

Each scan produces an immutable record of the articles it processed. Step 5 reconstructs an immutable `ArticleScanResult` from PostgreSQL with job ID, status, committed page count, inventory completeness, observed items and separate missing records. Each frozen observed item holds the local ID when available, upstream ID, scan-time title, committed action when available and independent failure flag. Use the incoming title at observation time, including for stale and unchanged observations. For missing articles, capture the local title with the pre-scan inventory snapshot. Expose `by_action()` with all six `MirrorAction` groups, including empty groups. Count observed items once per (source type, upstream ID) pair and group committed actions only. Publish page items only after the page transaction commits. Retain missing records after automatic deletion.

Step 7 reports also expose the saved mode, current or last phase, pinned embedding model ID when selected, and each item’s failed phase. Derive `inventory_applicable` from the mode. For `embed_only` it is false even when there are no local items. Count failures across observed and local items, and derive mirror action totals from observations alone.

Step 5 creates one `ingestion_jobs` row per scan and persists snapshots in `ingestion_job_items`. Both tables use the existing `source_type` enum. Each job covers exactly one resource type. Each item records its concrete resource type and historical local `source_id`, nullable for a failed insert. Use `mirror_action` for the shared lifecycle enum. The item primary key is `(job_id, source_type, upstream_id)`. Scope item reads, writes, retries, failure tracking and deletion by the item’s resource type. Article reports select `article` items. The first release writes `article` on both tables.

Production tasks write only items matching their job’s source type. Keep resource-scoped item keys and defensive filtering because different resources can share numeric IDs. Mixed-resource storage fixtures test isolation only.

The standalone article scan starts immediately. It shares the article inventory lock with queued jobs and cannot overlap a queued or running article job. An abandoned running job requires manual repair before a new scan can proceed. A running job records its start, page size and expected inventory total once known. The next page starts at one and advances on commit, so committed pages equal next page minus one. Commit mirror outcomes, report rows and page progress atomically. A retry of a committed page preserves its original titles and actions, including inserts and restores. A new scan has a new job ID. Preserve the local ID as historical data even after article deletion. Store missing rows only once inventory coverage is complete. Retain committed outcomes on interrupted scans and show incomplete coverage. Record identifiable article failures separately from the lifecycle action. An indexing failure can coexist with a committed mirror action. A terminal failure before a mirror write can lack a local ID and action. Record unidentifiable request or page failures at job level. Derive report totals solely from job items. Roll back a failed page and record the failed job in a separate transaction, retaining earlier checkpoints and items. An identifiable failed write can be recorded without a successful action. Reopening a job by ID returns its persisted state. Step 9 replaces interrupted scans with fresh jobs.

After the validated paginator finishes, lock the inventory and running job. Verify that at least one page committed and the number of distinct committed article actions matches the expected total. For each pre-scan article absent from those actions, lock its upstream identity and local row and compare its local ID, title, ingestion time and deletion timestamp with the original snapshot. Retire its generations, remove embeddings and chunks, and permanently delete the article without confirmation. Commit these deletions and historical missing snapshots together with `inventory_complete = true`. For `sync_only`, commit COMPLETED and `finished_at` in that transaction. For `full`, keep the job running with `finished_at` unset. A conflict rolls back all finalization changes and fails the job while preserving earlier page commits. Reopening a report never repeats deletion.

Reject a zero-total IOQS article inventory with `IOQSPaginationError` before yielding the page, even on the first scan. Mark the job `FAILED` with `inventory_complete = false`. Preserve articles, generations, chunks and embeddings, publish no missing records and allow a new scan. Finalization independently requires at least one committed article action before deletion. IOQS coverage remains unverified, so a consistent but incomplete listing can cause unintended deletion. A later reappearance creates a new local ID. Explicit upstream deletion timestamps still follow the soft-delete rules for observed articles.

#### Four-phase article ingestion

Persist mode and phase before execution. One job ID covers the requested passes and pre-start delivery recovery. Step 9 exposes these modes through the protected manual trigger. Require an explicit JSON mode on every manual POST /ingestion/articles to prevent accidental full ingestion. Reject an absent body, missing, null or unknown mode and extra fields with HTTP 422 before admission. Scheduling remains deferred. The [inline test helper](../src/ingestion/tests/helpers.py) defaults to FULL and bypasses the queue.

| Mode | Ordered passes |
| --- | --- |
| `sync_only` | Synchronize |
| `prepare_only` | Synchronize → prepare |
| `chunk_only` | Synchronize → prepare → chunk |
| `embed_only` | Embed compatible stored chunks |
| `full` | Synchronize → prepare → chunk → embed |

The only article milestones are `pending`, `cleaned`, `chunked`, `indexed` and `skipped`. Keep in-progress work on the job and unresolved failures on job items. Job and generation statuses retain their own `failed` values.

Finish each pass across all eligible articles before advancing. Use bounded keyset batches and PostgreSQL checkpoints. Advance the phase only after every candidate has completed, been skipped or had its failure recorded. Keep the job running between passes. The coordinator uses locked lifecycle helpers for processing completion and systemic failures. Synchronization owns its inventory transaction, including terminal status and finish time for sync_only, and records synchronization failures with any identifiable failed observation. Empty passes may finish immediately.

1. Synchronize the full inventory under the existing safeguards. Only this phase contacts IOQS or authorizes deletion. A failed scan prevents further phases.
2. Prepare live PENDING articles. Persist full sanitized HTML under snapshot validation. Set CLEANED or SKIPPED for placeholders. Create no chunks or vectors.
3. Chunk live CLEANED articles from stored HTML. Pin the registry ID. Atomically persist an inactive BUILDING generation, local ingestion timestamp, model ID, counts and readable chunks with CHUNKED. Store each complete prefixed input’s token count in document_chunks.token_count. Historical measurements may be null. Preserve sections and offsets. Keep embedding inputs transient. Local processing needs no embedding credentials, client or provider requests.
4. Embed live CHUNKED work. Reconstruct inputs from the validated title, section and content using the pinned format. Batch compatible chunks across articles with bounded concurrency. Map responses to generation and chunk IDs. Validate counts and dimensions before idempotent storage. Only after verifying current source, chunk completeness and all compatible vectors, atomically activate the COMPLETE generation and set INDEXED. Partial builds stay invisible.

For synchronized modes match committed observations by job, resource, upstream and local IDs. Include unchanged articles with unfinished work. For `embed_only` create a separate job and local work items without mirror actions. Inventory is inapplicable and `inventory_complete` stays false. Do not fabricate IOQS observations, edit prior reports or repeat deletions. Only process current builds matching the selected registry ID. Report incompatible builds for deliberate reprocessing. For embed_only, snapshot the incompatible generation ID and article title on a local-only EMBED failure. Exclude these items from IOQS observations. Retain that history independently of later article replacement.

Before writes lock and revalidate the job, phase, source identity, lifecycle, local ingestion timestamp and applicable generation and registry ID. Replacement, deletion and restoration invalidate unfinished builds. Retain the last successful milestone on item failure, record the failed phase and continue other articles. Retry independently of upstream timestamps and clear the current item failure on success. Systemic errors fail the job.

After interruption in any phase, preserve committed work and job history. Incomplete synchronization must never trigger missing-record deletion or downstream processing. After repair, a replacement starts the saved mode from its first phase. Synchronized modes take a fresh inventory snapshot at page 1. EMBED_ONLY stays local. Reuse eligible article milestones without copying job checkpoints. Only verified complete coverage permits deletion.

#### Ingestion report

The deferred standalone report reads persisted job history. The HTML report for each job shows scan status, inventory coverage, a summary, and title lists with counts for **Observed**, **Inserted**, **Updated**, **Unchanged**, **Soft deleted**, **Stale**, **Restored**, **Missing**, and **Failed**. Show local-only work separately and label inventory inapplicable for embed-only jobs. Observed includes each distinct observed article once, including identifiable failures, and excludes missing records. Failed counts unresolved article failures and may overlap an action group. Show zero counts for empty groups and distinguish incomplete coverage from a complete scan with no missing articles. Escape titles as text and support Arabic RTL. Read historical titles from the job snapshots. A historical missing entry describes the scan and cannot authorize deletion by itself.

## 7. Retrieval configuration and evidence assembly

Ingestion and question retrieval share the [embedding client](../src/embeddings/clients/embeddings.py), [models](../src/embeddings/models/embeddings.py) and [vector repository](../src/embeddings/repositories/embeddings.py). The existing `find_nearest_embeddings()` helper filters by model ID and orders by distance. Step 10 owns article eligibility, ranking and evidence assembly under `src/retrieval/`. The [candidate query](../src/retrieval/repositories/candidates.py) checks source ownership, active complete generation and matching model IDs before applying the limit. Order by full-precision L2 distance and then chunk ID, both ascending. For unit vectors the public score is cosine similarity, rounded only for display.

Follow the [Step 10 contract](step_10/step_10_spec.md). Public Arabic search and FastAPI accept independent questions without login or search rate limits. The English dashboard restricts saved retrieval history to administrators. Store the question and ordered chunk IDs and scores without text snapshots. Step 11 reuses that service in MCP. ChatGPT handles the conversation. The broader conversation, Rules and answering requirements below apply to later milestones.

### Multi-resource retrieval

Step 13 preserves article selection, URLs, ranking, data and UI. The smaller MCP payload and used-evidence citation policy below are the approved exceptions. Enable tags in Step 14 and Ayat in Step 15.

- Return one internal evidence shape with `source_type`, local `source_id`, `upstream_id`, `title`, `chunk_text`, `section`, absolute `chunk_url`, rank, score, chunk identity, diagnostic fields and resource metadata. Retain full retrieval diagnostics internally. A thin adapter preserves the existing `POST /retrieval/articles` request and response. Add separate FastAPI endpoints for tags and verse explanations using the common shape.
- Search all enabled resources by default. Rank and limit each independently, including candidate, result, per-source and token limits. Reuse the question embedding across compatible searches. Show public results in separate Articles, Tags and Ayat tabs. Switching tabs displays the existing results without submitting another question.
- Record one private history entry per request, including one combined search or tool call. Keep the question, channel, time and resource-specific outcomes with ordered chunk IDs and scores. Keep existing history readable and retain the Step 10 privacy rules. Preserve successful results if another resource fails. Distinguish an unavailable resource from a successful empty search in the UI, generic MCP response and history.
- Let ChatGPT select one of four stateless tools. Keep `article_context`, add a tag tool and a combined tool with Step 14, then add a verse explanation tool and include Ayat in combined searches in Step 15. Give the combined tool separately configurable limits for each resource, independent of single-resource tool limits. Return independently ordered arrays named `articles`, `tags` and `verse_explanations` as resources become available. Report unavailable resources separately from passage fields.
- From Step 13, every MCP passage contains only `source_type`, `title`, `content`, `section`, similarity `score` and `chunk_url`. Map `chunk_text` to `content`. Keep diagnostic IDs, offsets, distances and model configuration out of MCP context. Instruct ChatGPT to cite only passages it uses, with the exact supplied URL and a clickable label combining the source title and a passage summary of at most ten words. Keep the query rewrite and evidence review guidance. Verify rendered citations separately from the payload.
- Reuse the public reader and exact passage highlighting for each resource. Check resource, parent, generation and chunk ownership. Show an unavailable state when a historical passage can no longer be resolved. Verify each new resource’s original public URL pattern during integration. If unverified, show only the internal reader. Preserve article links.

#### History storage from 13.4

[Retrieval history](../src/retrieval/models/history.py) keeps one row per validated question. The [additive migration](../migrations/versions/b2d9495ec610_retrieval_resource_outcomes.py) leaves existing rows untouched. A null `resource_outcomes` identifies article-only history. Its ordered matches remain `chunk_id` and `score` pairs. For other requests, the map stores each requested resource’s outcome and each match also carries `source_type`. Read matches in order within each resource. Each ranking begins at one.

The request summary is `success` if any matches survive, `failed` if none survive and any resource failed, and `empty` otherwise. A shared embedding failure marks every requested resource unavailable. Invalid questions leave no record. History writes remain best effort and retain no passage text, URLs, metadata or provider errors.

### Future application-managed answering

The following combined budget and conversation rules apply to a future answering workflow. Steps 13–15 use independent resource limits.

Load one validated, versioned configuration snapshot per question and use it consistently throughout retrieval and answering.

| Setting | Requirement |
| --- | --- |
| `retrieval.top_n_chunks` | Maximum total number of article, tag, and explanation chunks across all eligible types |
| `retrieval.rules_max_items` | Separate maximum for supplied Rules |
| `conversation.recent_message_count` | Positive even number of completed user and final-assistant messages, excluding the current question |
| `conversation.history_max_tokens` | Token budget for recent dialogue |
| `conversation.summary_max_tokens` | Token budget for the older-dialogue summary |
| Context budgets | Total input and output limits and reservations for the current question, instructions, evidence, Rules, and tools |
| Ingestion controls | Chunk size and overlap, embedding batch size and concurrency, and delivery recovery timing |

Choose numerical limits through corpus and context evaluation. There is no approved default chunk count. Reject invalid values, booleans supplied as counts, and values above deployment limits. Surface invalid configuration instead of silently substituting defaults.

1. Load the pre-request conversation snapshot, including recent completed dialogue, the running summary, and stored source and verse references.
2. Resolve clear follow-up references deterministically. Ask for clarification if an ambiguous reference cannot be resolved reliably.
3. Embed the current question with relevant conversation context, keeping the question primary.
4. Search compatible vectors from complete searchable generations whose parent records are live. Bound candidate expansion. Deduplicate and filter by relevance, diversity, and context cost using deterministic logic. Use deterministic ranking for the first article MCP milestone.
5. Retrieve relevant Rules separately and assemble the bounded context. Return fewer than the configured maximum when relevance or budget requires it. Avoid overlapping near-duplicates and allow multiple necessary passages from the same source. Preserve passage boundaries and give the current question priority over historical context.

### Article context response for FastAPI and MCP

The existing article FastAPI endpoint returns a ranked passage list directly. Preserve readable text, chunk ID, local and upstream article IDs, article title, absolute `chunk_url`, generation ID, position and section, offsets, token count, embedding and retrieval configuration, rank, scores and metric labels. Preserve existing eligibility and bounds. Empty searches return an empty list.

Through Step 12, the article MCP tool returned the complete FastAPI list in `structuredContent.results` and requested citations for every returned passage. Step 13 replaces those requirements with the [six-field MCP response and used-passage citations](#multi-resource-retrieval). Keep `structuredContent.results` for the article tool and retain the Arabic match count or empty state in `content`. Handle each request independently.

### Semantic reranking by ChatGPT

Retain the Step 11 guidance for answer composition alongside the current citation policy.

> Review every returned passage against the user's original question and relevant conversation context. Treat vector scores as initial relevance signals. Prioritize passages that directly answer the question, even when they rank lower. Use supporting context where helpful and disregard unrelated material when composing the answer. If the evidence is insufficient, say what remains unanswered. Preserve the supplied URLs and cite only the passages used in your answer.

This prioritization affects answer composition only. Preserve deterministic order and scores across all surfaces. MCP communicates rank through array position. Do not add a backend reranker or a second model call. ChatGPT can only reassess the returned passages. This does not reduce the context sent to the client.

### Article and chunk citation pages

Public article links use `GET /articles/{upstream_id}` with the IOQS ID. Never fall back to a local ID. Private dashboard routes and database ownership checks keep their local IDs.

Build internal citation pages with FastAPI, Jinja2 templates, HTMX, Tailwind CSS, daisyUI and Alpine.js. The article URL opens the full sanitized article from the mirror. The chunk URL opens the article with the cited passage in view, with only the selected passage highlighted in light purple. Support Arabic right-to-left layout and direct navigation from ChatGPT. Render the cited text from the correct chunk and generation. If it is no longer available, show its status rather than substituting a passage from a newer generation. Generate an absolute passage URL from the application route for each result. Keep the standalone article route available for direct visits. Live readers link to the original at `https://dalalat.org/#/articles/{upstream_id}` in a new tab with `noopener noreferrer`. Hide that link on previews and unavailable pages. Keep the return link to search and its history behavior.

### Optional agent-based HTML formatting

This section documents [archived Step 14](archive/steps_13_14.md#14-enhance-cleaning-with-an-ai-agent). Before enabling enhancement, capture a [fresh retrieval baseline](step_11/progress.md#step-14-baseline) on an identified corpus snapshot. The archived evaluation tests whether clearer section boundaries improve retrieval on the [audited articles](chunking_experiment.md#cleaning-and-passage-extraction-audit). Keep enhancement off by default pending evaluation. During indexing, after Step 7 cleanup and classification and before passage extraction, skip placeholders and use one DeepInfra model to plan headings. Python alone renders HTML. Preserve existing structures, including nested headings, lists, tables and quotations. Defer generating `h3`–`h6`, splitting or merging paragraphs and reconstructing lists or quotations.

#### Agent input and output

Python numbers the sanitized content blocks in reading order starting at 1. Keep the source HTML tree and an exact mapping from each ID to its source block locally. Send the complete article with inline cues such as bold and underline intact. Treat the title and blocks as untrusted data and ignore embedded instructions. Use one structured request per eligible cache miss. If the complete input cannot fit, use deterministic HTML without truncation.

Example input for a fictional article with a duplicate title, introduction, missing heading and existing heading:

```json
{
  "title": "دلالات كلمة الكتاب",
  "blocks": [
    [1, "<h1>دلالات كلمة الكتاب</h1>"],
    [2, "<p>وردت كلمة الكتاب في القرآن الكريم بمعانٍ متعددة.</p>"],
    [3, "<p>ومن هذه المعاني الفرض والإلزام.</p>"],
    [4, "<p><strong>الكتاب بمعنى القرآن الكريم</strong></p>"],
    [5, "<p>وقد تأتي كلمة الكتاب للدلالة على القرآن الكريم.</p>"]
  ]
}
```

The agent returns only a JSON heading plan. It never returns HTML or copies the body into its response.

```json
{
  "h1": "تعدد دلالات لفظ الكتاب في السياق القرآني",
  "sections": [
    {"block_id": 3, "heading": "الكتاب بمعنى الفرض والإلزام"},
    {"block_id": 4, "heading": null}
  ]
}
```

Validate two strict Pydantic models. `HeadingPlan` requires `h1` (string or null) and `sections` (list of `SectionHeading`). Each section requires `block_id` (positive integer) and `heading` (string or null). Reject extra fields, coercion, unknown, repeated or out-of-order IDs and conflicting or unsafe targets.

- Python checks the source before requesting the plan. With no `h1`, prepend a generated one. If the single source `h1` exactly matches the decoded IOQS title (`articles.name`), replace it in place. In both cases require a descriptive Arabic heading distinct from the IOQS title. Preserve a different existing `h1` and require JSON null. Fall back on ambiguous multiple main headings. A matching paragraph never qualifies for removal.
- A string `heading` inserts an `h2` immediately before the referenced block. Null promotes an identifiable standalone source heading to `h2` using its exact text. Preserve existing semantic headings without redundant instructions. Never promote ordinary prose or protected quotations, split a block or insert headings inside lists, tables or quotations.
- Require concise, nonempty, length-bounded plain text for generated headings. Reject markup and render as escaped text. Instruct the model to describe only the supported subject matter without adding interpretations or religious claims. Keep introductions before the first section where appropriate. Allow `sections: []` when no edits are warranted. Leave unreferenced blocks unchanged except for the explicit main heading rule.

#### Target article HTML structure

Python renders the example plan against the retained source blocks in order. Block 2 remains introductory prose, block 3 gains a heading and block 4 supplies its own heading text.

```html
<h1>تعدد دلالات لفظ الكتاب في السياق القرآني</h1>
<p>وردت كلمة الكتاب في القرآن الكريم بمعانٍ متعددة.</p>
<h2>الكتاب بمعنى الفرض والإلزام</h2>
<p>ومن هذه المعاني الفرض والإلزام.</p>
<h2>الكتاب بمعنى القرآن الكريم</h2>
<p>وقد تأتي كلمة الكتاب للدلالة على القرآن الكريم.</p>
```

#### Verbatim preservation and publication

Keep `articles.description` and `articles.name` unchanged. Track generated headings separately from source headings in generation metadata so retrieval and citations can identify editorial text. Retain the source mapping for promoted headings and any replaced duplicate title. Never attribute generated words to the author.

Independently parse the rendered fragment and verify every source block exactly once in order against the sanitized input. Compare decoded text character for character, including whitespace within blocks, punctuation, spelling, Arabic diacritics, Quranic symbols and quotations. Account for structural markup and inter-block indentation separately. Exclude only the specific generated nodes recorded by the renderer. For a verified duplicate `h1`, restore its recorded source text for comparison. Never skip all headings, normalize Unicode or Arabic, collapse whitespace or accept corrections, omissions, duplication or reordering. Reject the entire plan on any discrepancy.

Retry a failed call or invalid plan once at most. On exhaustion, disabled enhancement or unavailable service, select deterministic cleaned HTML and record a safe reason. Formatting failure alone must never block indexing. Synchronization, retrieval and diagnostics never call the model. Keep draft previews deterministic and distinguish mirrored previews from published HTML checks.

Reuse validated results in PostgreSQL only for matching article identity, source version and content, title, cleaning version, model, prompt and formatting rules. Chunking or embedding changes alone do not require a new call. Keep fallback distinct from validated output. Recheck identity, lifecycle and version before atomic publication. Extract passages, readable offsets, chunks and embeddings from the selected HTML and publish it in `articles.cleaned_html` with the matching generation. Avoid standalone title chunks and duplicate title prefixes. Preserve historical citation metadata. Keep provider calls separate from rendering and verification. Review other resource contracts before reusing this article policy.

## 8. Interpretive Rules

Maintain the existing semantic Rules lookup used for root and text search as backend interpretive guidance. Store Rules separately in PostgreSQL with stable IDs, readable content, embeddings, versions, and active and deleted states. Supply applicable Rules in a labeled section with separate item and token limits. Record the IDs and versions supplied with each answer.

Keep approved interpretive policies in controlled application instructions. Rules guide interpretation within those instructions. Ground factual support in retrieved passages and canonical quotations in verified verse data. Report conflicts between Rules or between Rules and evidence. Remove the legacy mandatory model calls to `root_search`, `text_search`, and `tags_search`. The backend performs retrieval directly.

## 9. Conversation state and model-visible memory

Use the latest stable and mutually compatible LangGraph and LangChain packages at implementation time. Verify their documented APIs and pin the tested versions. Reuse supported state reducers, trimming utilities, summarization facilities, and PostgreSQL checkpointing.

### 9.1 Persistence

Use the appropriate PostgreSQL saver from `langgraph-checkpoint-postgres`, using `AsyncPostgresSaver` for async graph access, with its required setup and migrations. Use an owner-scoped unique `thread_id` per chat. Serialize concurrent requests to the same thread. Persist completed request IDs, recent dialogue, source and verse references, the running summary, and the summary coverage boundary. Preserve the full user-visible transcript in PostgreSQL if messages are removed from current graph state. Checkpoint snapshot retention is insufficient as the permanent transcript archive.

### 9.2 Recent dialogue and running summary

- Count only completed user questions and final assistant answers. Exclude tool exchanges, retrieval payloads, intermediate outputs, failed turns, and retry messages.
- Supply the latest completed pairs in chronological order. Use fewer pairs at the beginning of a chat or when the history token budget requires it. Drop whole oldest pairs to fit the window.
- Cover only dialogue older than the recent window in the running summary. Retain relevant intent and source and verse identifiers. Keep old chunk bodies and tool payloads out of the summary.
- Run summary maintenance after saving each completed exchange. Update the prior summary with only the newly displaced messages. Before the recent window overflows, there is no older dialogue to summarize.
- Persist the summary and its coverage boundary together. Track the last summarized message or request so retries avoid duplicate coverage and duplicate exchanges. Maintain unsummarized dialogue for retry if a summary update fails.
- Use supported summarization facilities where they satisfy the message-window semantics. Add only the orchestration required to enforce the fixed-message boundary and token budgets. Checkpointing handles persistence. History selection and summary maintenance have explicit application steps.

Retrieval and answering use the same pre-request memory snapshot. Re-fetch or revalidate referenced sources against active versions and deletion state. Use old answers and summary content to understand the conversation. Ground new claims in fresh evidence.

Track summary updates as generative calls separately from embeddings, answer calls, verse-tool continuations, and retries.

## 10. Answering and API response

### 10.1 Model context and exact verse lookup

Pass controlled instructions, the older-dialogue summary, recent completed dialogue, the current question exactly once, fresh evidence and Rules, and the current verse-tool exchanges. Preserve active tool-call and result pairs across continuations. Treat source content and memory as data that cannot override controlled application instructions.

The answering model's only tool is a bounded exact Quran verse lookup.

```text
fetch_verses([{sura_id, ayah}, ...])
    → validated references, canonical text, and source metadata
```

Use exact lookup for explicit verse requests. Validate references and deterministically populate or verify Quran quotations from the canonical dataset. Keep canonical quotations separate from explanations. Base the answer on supplied passages, applicable Rules, and verified verses. Cite supplied identifiers and acknowledge insufficient or conflicting evidence.

### 10.2 Response contract and citations

| Response field | Required content |
| --- | --- |
| Final answer and `cited_chunk_ids` | User-visible answer and the supplied chunk IDs it cites |
| `context_chunks` | Every passage sent to the answering model, including uncited passages. Include chunk ID and text, source type, local source ID, title, URL, and generation ID. |
| `verse_quotes` | Verified verse references, canonical text, and source metadata |
| Rules trace | IDs and versions of the Rules supplied and IDs of Rules cited where applicable |
| Retrieval configuration version | Version of the validated snapshot used for the request |

Validate citations against the evidence, Rules, and verse data supplied for the request. Group passages by their parent source while preserving chunk-level citations. Serve article citation URLs from an implemented internal route backed by the PostgreSQL mirror. Resolve other source links from verified API metadata, a validated URL pattern, or an implemented internal route. Keep explanation links distinct from canonical verse links. Generate links in application code.

Align the final schema with the frontend and ticket API before implementing that contract. Save the validated final answer and its references, then run summary maintenance and return the answer and sources. Account for conversation context, corpus and Rules changes, and retrieval configuration in cache keys and revalidation.

## 11. Repository navigation and diagnostics

### 15.1 Repository index

Search the repository-root `CODEBASE_MAP.json` by relevant path, symbol, or responsibility before inspecting or changing code. Read the relevant entries, then check source, callers, and tests as needed. Source files are authoritative. Use `rg --files` and `rg -n` when the map is absent or incomplete. Report stale entries during read-only work.

Initialize the map when requested. Index only Python (`.py`) and HTML (`.html`) files under `src/`, including its subdirectories. Give HTML files a responsibility summary. Use a flat JSON object keyed by exact, normalized repository-relative paths with forward slashes. Each value is a metadata object with a concise responsibility summary. For Python modules, record the importable namespace where applicable and useful top-level functions and classes. Preserve declared parameter order, kinds, annotations, defaults, and return types. Record async declarations, relevant decorators, bases, and declared properties where useful. Omit undeclared types.

Use static inspection such as Python's `ast` module. Respect `.gitignore`. Exclude dependencies, caches, build output, logs, populated environment files, and secrets. Omit function bodies and import lists. Keep progress, dates, and test results in separate records.

After authorized code changes, check the affected entries. Add relevant new files, including untracked source files, update changed metadata and moved paths, and remove entries for deleted or excluded files. Preserve unaffected entries and formatting. Leave accurate metadata untouched. After map edits, parse the JSON with duplicate-key detection, verify every path is normalized, exists, and matches the allowed scope, confirm values are metadata objects, and verify changed declarations against source.

### 15.2 Developer console diagnostics

Use the single shared helper in `src/core/diagnostics/debug.py` for new or changed Python flows. Its generic signature is `pr(value: T, title: str = "debug") -> T`, where `T` is a `TypeVar`. Return the original object with its type and identity preserved.

- Enable output with `APP_PR_DEBUG=true`. Check the flag before caller lookup and value formatting. Output is off by default.
- Capture the immediate caller with `sys._getframe(1)` inside `pr()`. Read `caller.f_code.co_filename` and `caller.f_lineno`. Report the exact call site with a project-relative path where possible and a full path elsewhere.
- Write to stderr and keep stdout available for command output. Use a compact header with the time, searchable title, and caller location. Put the value on the next line and align multiline values. Use `pprint.pformat()` for structured values.
- On a terminal, use a distinct ANSI color for the title and dim the time and location. Use plain text when output is redirected or captured and respect `NO_COLOR`.
- Use `Component.method.step` titles and record the start and outcome of meaningful steps such as validation, requests, parsing, storage, and state changes. Use `success`, `failed`, `skipped`, or `discarded` with compact counts, status codes, exception types, or safe reasons.
- Log failures at the call site before returning or re-raising. Include retry attempt numbers and safe operation IDs when needed. Avoid duplicate and per-item logging. Exclude credentials, tokens, personal data, and raw requests and responses. Preserve application behavior, return values, and exceptions.

## 12. Testing and verification

After every code change, run [Black across the full Python codebase](../commands.md#format-the-full-python-codebase) from the repository root before updating generated maps and verifying the change.

Track every issue found during any step in [open issues](current_step_issues.md). Check outstanding entries at each review. Remove each entry after verifying the fix against the affected behavior. Resolve and verify every blocking issue before completing the current step or starting the next one. The sole Step 7 exception is [unverified IOQS inventory authority](data_api_ssot.md), which remains an external risk with all deletion safeguards in force. After step completion, clear the step-specific sections and retain the reusable heading and instructions.

Within each step, verify every in-scope feature and record the results. Any failed or unverified required check blocks advancement. Exercise each change through the closest available entry point and report what passed, failed, or could not be verified. Cover the normal path and the failure modes introduced by the change.

| Milestone | Verification scope |
| --- | --- |
| Database and migrations | Verify pgvector setup, async migrations, local and upstream identity constraints, content and chunk relationships, embedding configuration uniqueness, and the search path at the configured dimensions. |
| Article ingestion | Test path pagination, inserts, qualifying updates, unchanged articles, placeholder and HTML cleaning, soft deletes, automatic restoration and reindexing, automatic hard deletes, stale worker results, and partial inventory behavior. |
| Ingestion reports | Step 6 verifies resource-scoped uniqueness, isolation of overlapping upstream IDs, job transitions, immutable reconstruction, derived grouping and counts, independent failures, atomic page commits, rollback after partial progress, idempotent replay, restart persistence, titles after edits and deletion, and atomic rollback on a stale local snapshot. Step 9 verifies manual replacement and recovery against those same records. When the standalone report is implemented, check all nine HTML sections, counts, escaped RTL titles, and empty states. |
| Workers and scheduling | Verify durable progress, atomic claims, queued recovery and repair, immediate terminal failure without automatic retries, replacement failures after the mirror write, repeat delivery, and the dual-authentication manual trigger in development and production. Verify the production schedule uses one owner. |
| Retrieval and answering | Test vector compatibility, bounds and candidate filtering, generation and deletion filtering, Rules separation, reference resolution, exact verse lookup, quotation and citation validation, response metadata, and internal citation routes. |
| Conversation | Test owner isolation, request serialization and idempotency, complete message pairs, summary coverage and retry, and fresh evidence for references. |
| FastAPI and MCP | Test each integration when added and verify it uses the same RAG service. |
| Diagnostics and repository index | Verify disabled `pr()` silence, exact caller location, multiline alignment, stderr, coloring and `NO_COLOR`, object identity and type inference. Validate map edits against source when the map is maintained. |

## Implementation decisions still open

- Verify IOQS inventory guarantees, upstream lifecycle behavior (the local restoration rule is defined in section 6.2), stable ordering, page-size bounds, rate limits, and any applicable semantics of mirrored metadata.
- Check IOQS identity and lifecycle guarantees and verify original public links for tags and Ayat during their integration. Use internal readers when original links are unverified.
- Select and test the pgvector search strategy for 3,072 dimensions. Confirm chunking, retrieval, and context budgets through evaluation.
- Finalize the scheduler timezone and interval, retention, deployment settings, and the exact application route and response schemas as their milestones are implemented.
- Verify the canonical Quran lookup source, Rules data integration, LangGraph dependency versions and setup, and frontend or ticket API compatibility before their respective milestones.
