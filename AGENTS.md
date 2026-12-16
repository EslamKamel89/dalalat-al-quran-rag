# Repository instructions

## Project references

- [Project specification](docs/spec.md) defines application behavior and engineering requirements.
- [Approved master plan](docs/master_plan.md) defines the order and scope of implementation and testing.
- [Progress tracker](docs/progress.md) records step status, completion dates, verification, and approved divergences.
- [IOQS API observations](docs/data_api_ssot.md) documents the upstream article endpoint and observed responses.

## Work through the plan

- Check the plan and progress tracker before beginning a step. Keep implementation and testing paired in plan order.
- For implementation steps, provide code in chat with exact target paths and edit locations. The user applies the implementation manually.
- Generate only one focused batch at a time. Review the working tree before the first batch. After each batch, stop until the user confirms they applied it. Review the actual diff, including staged and unstaged edits and relevant untracked files, before generating more code. Summarize what changed and adapt the remaining work to the user's implementation. If a correction is needed to proceed, provide it as the next batch and review it after application. Review the final batch before moving to testing.
- Start with the feature entry point. Explain what calls it, give a short example, and sketch the flow with numbered `TODO` comments in execution order. Work through each TODO from top to bottom, following new calls down to their leaves before moving to the next TODO. Introduce dependencies where first needed. Finish with the completed entry point and any prerequisites for running it.
- Guide Steps 15B and 16B in manual batches with exact commands, expected results and checks. Review redacted results and any file changes before continuing. Use a named Cloudflare Tunnel for local team testing before Step 16. After Step 16, deploy to EC2 and transfer the verified local PostgreSQL data once, following the [deployment plan](docs/master_plan.md#16b-deploy-to-ec2-and-transfer-postgresql). Preserve production data on subsequent releases. Begin scheduling only after production verification.
- For testing steps, add tests and test-only fixtures directly to the repository. Run the relevant checks and report what passed, failed, or could not be verified. If application changes are needed, provide the fix in chat and rerun the checks after it is applied.
- Update progress when a step is completed. Record divergences and new decisions in the notes with the date, step, rationale, and impact on later work.

## Navigate and maintain the code

- Search [CODEBASE_MAP.json](CODEBASE_MAP.json) for relevant paths or declarations, then inspect the authoritative source and relevant callers or tests. Fall back to `rg --files` and `rg -n` if needed.
- The map covers only `.py` and `.html` under `src/`. Use static inspection and respect `.gitignore`. Check affected entries after code changes and validate map edits for duplicate keys, path scope and existence, and agreement with source declarations.
- Organize application code by feature under `src/`. Keep shared wiring, configuration, and diagnostics separate. Use the shared `pr()` helper for developer diagnostics in new or changed Python flows. Keep sensitive data and raw payloads out of diagnostics.
- Use Python's built-in `venv` for local tooling and tests. Use Docker Compose for application runtime and integration checks.

## Current delivery scope

Deliver IOQS article ingestion, FastAPI context retrieval, and the stateless MCP article context tool. Return ranked chunks with traceable metadata and absolute article and chunk citation URLs. ChatGPT handles conversation and answer generation. Use the local manual ingestion trigger first and implement production scheduling after MCP verification. Follow the spec and plan for citation pages and later retrieval quality work.
