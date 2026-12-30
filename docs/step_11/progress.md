# Step 11 progress

[Specification](../spec.md#article-context-response-for-fastapi-and-mcp) · [Checkpoints](checkpoints.md) · [Open issues](../current_step_issues.md)

**Step 11 complete · 2026-12-26.** The operator accepted the private integration. The operator also reported a successful [production ChatGPT test](../step_12/progress.md#cutover-and-acceptance) after moving to EC2. See [deferred production verification](../step_12/progress.md#deferred-verification). [Archived Step 13](../archive/steps_13_14.md#13-publish-the-app-to-the-chatgpt-store) covers ChatGPT Store publication and community sharing.

| Checkpoint | Status | Evidence |
| --- | --- | --- |
| [11A.0 Establish a permanent public hostname](checkpoints.md#11a0-establish-a-permanent-public-hostname) | Complete | [Public HTTPS checks](#verification-log) |
| [11A.1 Complete the MCP server](checkpoints.md#11a1-complete-the-mcp-server) | Complete | [Server checks](#verification-log) |
| [11A.2 Register a custom MCP server](checkpoints.md#11a2-register-a-custom-mcp-server) | Complete | [Private registration and mobile test](#private-registration) |
| [11B.1 Test privately through ChatGPT](checkpoints.md#11b1-test-privately-through-chatgpt) | Complete | [Private testing](#private-testing) |

## Platform verification

The [OpenAI FAQ](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) describes connecting a custom MCP server as web-only. The operator confirmed that the installed plugin works in the ChatGPT mobile app.

## Verification log

2026-12-26 · 11A.0 and 11A.1 · Operator confirmed server setup. On `https://dalalat.rag-ai.org`, the homepage, [article 64](https://dalalat.rag-ai.org/articles/64) and a [recorded passage](https://dalalat.rag-ai.org/articles/619/generations/1325/chunks/26853) returned HTTP 200. Anonymous requests to the jobs and retrieval history dashboards redirected to login with HTTP 303. POST `/mcp/` with `tools/list` returned only `article_context` with the read-only hint. GET returned 405.

2026-12-26 · 11A.1 · The branch verified FastMCP discovery and retrieval with a temporary MCP client and disposable PostgreSQL. The latest mount check passed seven tests. Tool discovery also succeeded at `https://diagnostics.rag-ai.org/mcp/`. That earlier development check preceded the permanent hostname.

2026-12-26 · 11A.1 · [Permanent MCP coverage](../../src/retrieval/tests/storage/test_context.py) uses the SDK client against the mounted FastMCP app with disposable PostgreSQL and controlled embeddings. Verified discovery, stateless calls, host and origin rejection, input validation, API parity, text citations, empty and failed searches, single history writes and response preservation when recording fails. Full regression passed 476 tests and 28 subtests. Black checked 149 Python files, Pyright passed all four changed modules and the source map matched 188 paths. Live tunnel and ChatGPT checks remain separate.

2026-12-26 · 11A.1 citation revision · Each API and MCP result now exposes only `chunk_url`. MCP places the evidence in `structuredContent.results` and reports the match count or empty state in text. The initial title-only link format was superseded by the [private testing decision](#private-testing). The shared reader opens the upstream original in a new tab for available articles only. The shared layout serves the versioned 256 × 256 favicon.

The full suite passed 476 tests and 28 subtests, including OpenAPI and MCP schema checks, structured output parity, reader navigation, preview exclusions and favicon checks. Black, the frontend build, the ingestion map and all 188 source paths passed. Pyright reported the same eight existing settings constructor diagnostics in `src/core/tests/runtime/test_app.py` as the staged baseline.

### Private registration

2026-12-26 · 11A.2 complete · The operator registered دلالات القرآن as a private ChatGPT plugin at `https://dalalat.rag-ai.org/mcp/` and reported successful use on mobile. See the [Arabic setup guide](dalalat-setup.pdf). The former public submission plan is now archived.

### Private testing

2026-12-26 · The operator accepted private testing and reported good results from the tool instructions. Live discovery previously confirmed that the direct tool worked with the widget disabled. IOQS rejected the additional setup, so the widget and its configuration were removed. Private testing is now the only Part B checkpoint.

ChatGPT reads the ranked passages from `structuredContent.results`. Each citation uses the exact article title, an em dash and a passage summary of at most ten words. The [MCP contract test](../../src/retrieval/tests/storage/test_context.py) checks the instruction, the single read-only tool and the absence of UI metadata and resources.

After removal, the full regression suite passed 476 tests and 28 subtests. The six retrieval and MCP tests also passed separately with the final ten-word instruction. Black, the frontend build and the ingestion map check passed.

2026-12-26 · Final contract review · The SDK client verified that discovery and successful calls omit both MCP Apps and legacy widget metadata. Resource and resource-template lists were empty. Discovery instructions require one source line per article, unchanged passage URLs and a separate title and summary label for each passage. The full suite passed 476 tests and 28 subtests in 102.47 seconds. Black checked 149 Python files, focused Pyright passed both changed modules and the source map matched 188 paths. These checks verify the instructions sent to ChatGPT. They do not exercise live answer formatting.

Separate desktop and mobile screenshots, live tunnel management and CSRF results, a matched live history entry and the Step 14 comparison dataset were not recorded.

## Main discussion review · 2026-12-26

The MCP count now uses «عدد المقاطع ذات الصلة» for every positive count. Extended the SDK checks to reject embedded nulls and caller-supplied channels before embedding and verify one embedding call for two returned passages. Confirmed structured FastAPI parity, exact passage links, history isolation and absence of widget resources. The Step 14 comparison requires a fresh baseline because private testing did not produce a dataset.

Full regression passed 476 tests and 28 subtests in 107.15 seconds with disposable PostgreSQL. Black checked 149 Python files. The frontend build, dependency check, ingestion map regeneration and check, 188 source paths, 450 functions, 97 classes and 666 local documentation links passed. Pyright passed seven changed modules. The eight existing settings-constructor diagnostics remain in unchanged lines of `src/core/tests/runtime/test_app.py`. No additional live ChatGPT or tunnel checks were performed.

## Step 14 baseline

This historical heading refers to [archived AI-assisted cleaning](../archive/steps_13_14.md#14-enhance-cleaning-with-an-ai-agent).

The comparison table is empty. Before enabling AI-assisted cleaning, capture a fresh baseline with enhancement disabled and identify the corpus snapshot. Use the same questions and retrieval settings for the cleaning comparison. Start with «ما الفرق بين منه وفيه؟». Record the corpus version or generation IDs, B24 settings and evaluation date alongside the observations.

| User question | Tool question | Expected evidence | Ranked article and chunk IDs with scores | Evidence used or missed | Citation accuracy |
| --- | --- | --- | --- | --- | --- |
