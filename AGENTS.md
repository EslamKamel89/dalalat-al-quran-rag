# Repository instructions

## Project references

- [Project specification](docs/spec.md) defines application behavior and engineering requirements.
- [Approved master plan](docs/master_plan.md) defines the order and scope of implementation and testing.
- [Progress tracker](docs/progress.md) records step status, completion dates, verification, and approved divergences.
- [IOQS API observations](docs/data_api_ssot.md) documents the upstream article endpoint and observed responses.

## Work through the plan

- Check the plan and progress tracker before beginning a step. Keep implementation and testing paired in plan order.
- For implementation steps, provide code in chat with exact target paths and dependency-ordered edits. The user applies the implementation manually.
- For testing steps, add tests and test-only fixtures directly to the repository. Run the relevant checks and report what passed, failed, or could not be verified. If application changes are needed, provide the fix in chat and rerun the checks after it is applied.
- Update progress when a step is completed. Record divergences and new decisions in the notes with the date, step, rationale, and impact on later work.

## Navigate and maintain the code

- Search [CODEBASE_MAP.json](CODEBASE_MAP.json) for relevant paths or declarations, then inspect the authoritative source and relevant callers or tests. Fall back to `rg --files` and `rg -n` if needed.
- The map covers only `.py` and `.html` under `src/`. Use static inspection and respect `.gitignore`. Check affected entries after code changes and validate map edits for duplicate keys, path scope and existence, and agreement with source declarations.
- Organize application code by feature under `src/`. Keep shared wiring, configuration, and diagnostics separate. Use the shared `pr()` helper for developer diagnostics in new or changed Python flows. Keep sensitive data and raw payloads out of diagnostics.
- Use Python's built-in `venv` for local tooling and tests. Use Docker Compose for application runtime and integration checks.

## Current delivery scope

Deliver IOQS article ingestion, FastAPI context retrieval, and the stateless MCP article context tool. Return ranked chunks with traceable metadata and absolute article and chunk citation URLs. ChatGPT handles conversation and answer generation. Use the local manual ingestion trigger first and implement production scheduling after MCP verification. Follow the spec and plan for citation pages and later retrieval quality work.
