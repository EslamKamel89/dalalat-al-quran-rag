# Step 11 — Stateless MCP server and direct ChatGPT connection

[Master plan](../master_plan.md#11-stateless-mcp-server-and-chatgpt-connection) · [Specification](../spec.md#article-context-response-for-fastapi-and-mcp) · [Progress](progress.md) · [Open issues](../current_step_issues.md)

**Complete · 2026-12-26.** Next is [Step 12, AWS EC2 release](../master_plan.md#12-prepare-production-and-deploy-to-aws-ec2).

**Starting point.** Step 10 supplies [ranked evidence and history recording](../../src/retrieval/services/context.py), [B24 defaults](../../commands.md#retrieval-settings) and [public citations](../../src/articles/routes/citations.py). Keep ChatGPT responsible for conversation and answers. Keep direct MCP access after publication.

Use «ما الفرق بين منه وفيه؟» throughout. In the [Step 10 evaluation](../step_10/progress.md#corpus-evaluation), the direct explanation from IOQS article 64 ranked second. Use fixed fixtures for automated checks and record the actual order for live questions.

Pause after each implementation batch. Use small manual batches for operations with exact commands, expected results and redacted evidence.

## Part A — Public hostname, server and private registration

### 11A.0 Establish a permanent public hostname

Route `https://dalalat.rag-ai.org` through the existing Cloudflare Tunnel. Set `APP_PUBLIC_ORIGIN` to that origin so MCP and absolute citations retain the same public URLs when the backend moves to EC2.

**Pass when** — Record the chosen hostname. Verify HTTPS, the public landing page and anonymous article and passage links on that host.

### 11A.1 Complete the MCP server

Start at FastAPI’s `/mcp/` mount. Expose one read-only article context tool. Pass each independent question to `retrieve_articles()` with `channel="mcp"`. Preserve the FastAPI evidence fields, order, scores and absolute URLs. Keep conversation state and management operations outside the tool.

Include [semantic prioritization and citation guidance](../spec.md#semantic-reranking-by-chatgpt) in discovery. Ask ChatGPT to consider all passages, favor direct evidence, acknowledge gaps and group every distinct passage link by article. Omit source lines for empty results.

**Pass when** — A real MCP client discovers only the intended tool, exposes its instructions and verifies FastAPI parity, independent calls, invalid input, empty results and safe failures. Check one history entry per valid invocation with the submitted question, outcome and ordered IDs and scores. A history write failure preserves the retrieval response.

### 11A.2 Register a custom MCP server

Verify anonymous access to `/mcp/` and citations, dashboard session protection, management authorization and CSRF through the tunnel. In ChatGPT, choose **Add custom MCP server** with `https://dalalat.rag-ai.org/mcp/` and no authentication. Confirm discovery and one Arabic invocation. Check that the submitted question and ordered matches appear once in private history.

## Part B — Private testing

### 11B.1 Test privately through ChatGPT

**Complete · 2026-12-26** · [Verification record](progress.md#private-testing)

Verify management authorization and CSRF through the tunnel. Confirm one matching MCP history entry per valid invocation. Replay the running example. If the direct explanation ranks first, add a question whose direct evidence ranks lower. Compare the user prompt, submitted tool question, saved order and answer. Include multiple articles, several passages from one article, long passages, empty results, insufficient evidence and retrieval errors.

**Pass when** — Check Arabic answers on desktop and mobile. Verify that each citation opens the highlighted passage. Follow the reader’s original article link and verify its IOQS ID. Check that the answer uses direct evidence and preserves one source line per distinct article with all its distinct passage links, including unused evidence. Confirm one history entry per valid tool invocation. For two passages from the same article, check that the source line contains two clickable labels. Each must use the full article title, an em dash and a passage-specific summary of at most ten words. Only the summary counts toward the limit.

See the [acceptance record and verification gaps](progress.md#private-testing). The [archived cleaning baseline](progress.md#step-14-baseline) will be captured before enabling enhancement.
