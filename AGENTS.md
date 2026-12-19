# Repository instructions

## Project references

- [Project specification](docs/spec.md) defines application behavior and engineering requirements.
- [Interactive ingestion map](docs/ingestion_map.html) shows the four phases, current entry points, typed signatures and source locations. At every batch and checkpoint review, including corrections, and after any other ingestion change, review the flow, status notes and function groups in `scripts/ingestion_map.py` and `scripts/ingestion_map.template.html`. Regenerate with `.venv/bin/python scripts/ingestion_map.py` and verify with `.venv/bin/python scripts/ingestion_map.py --check` before staging. Keep planned connections distinct from implemented calls.
- [Approved master plan](docs/master_plan.md) defines the order and scope of implementation and testing.
- [Progress tracker](docs/progress.md) records step status, completion dates, verification, and approved divergences.
- [Open issues](docs/current_step_issues.md) tracks unresolved findings for the current step only.
- [IOQS API observations](docs/data_api_ssot.md) documents the upstream article endpoint and observed responses.

## Step 7 queue commands

When the user says `implement checkpoint <number>` for the Step 7 queue (1–12, optional leading zero), read the [execution plan](docs/autonomous_step_7/plan.md) and [queue progress](docs/autonomous_step_7/progress.md). Execute only that numbered checkpoint directly, including corrections, tests, map regeneration, review and staging. This command replaces manual copying and confirmation pauses for that checkpoint only. Never commit. Outside this queue use the normal workflow below.

## Work through the plan

- Read [open issues](docs/current_step_issues.md) before each step and checkpoint. Maintain the file directly during implementation, review, testing and operations. Record every issue when found. After verifying a fix, remove its entry. Keep open entries across checkpoints within the same step. Open issues block completion and advancement. The sole Step 7 exception is unverified IOQS inventory authority. Keep it documented in project progress and the API observations without blocking Step 7 closure or entry into Step 8. After completing the step, reset the file to its reusable heading and instructions.

- Check the plan and progress tracker before beginning a step. Keep implementation and testing paired in plan order.
- For implementation steps, provide code in chat with exact target paths and edit locations. The user applies the implementation manually.
- Before every manual batch, including the first batch and corrections within a checkpoint, review the working tree and stage the reviewed changes with `git add -A` from the repository root. Verify that no unstaged changes or non-ignored untracked files remain. Use the Git index as the baseline for that batch. Leave commits to the user unless explicitly requested.
- Generate only one focused batch at a time. Stop until the user confirms they applied it. Before staging again, review `git diff` against the baseline, inspect new untracked files and check `git diff --cached` for changes to the baseline. Summarize what changed and adapt the remaining work to the user's implementation. If a correction is needed to proceed, provide it as the next batch and review it after application. Review and stage the final batch before moving to testing.
- For every new HTML page, treat the static UI as the first checkpoint. Provide the complete styled template in chat with its exact destination under `src/<feature>/templates/`. The user copies the file into place. Use representative static examples without HTMX, Alpine.js or live data. Stop and review the copied template before giving the user targeted integration edits in a later checkpoint. Preserve the markup, styling and user changes. Follow the [page workflow](docs/spec.md#html-pages-and-feature-ownership).
- In every future code checkpoint, include concise inline comments with realistic, fictional examples that trace data through the key operations. Place each example beside the code it explains. Show inputs, the decision or transformation and the resulting values using the actual variable names. Keep examples consistent across calls and avoid sensitive data, raw payloads and comments that merely repeat the code.
- Start with the feature entry point. Explain what calls it, give a short example, and sketch the flow with numbered `TODO` comments in execution order. Work through each TODO from top to bottom, following new calls down to their leaves before moving to the next TODO. Introduce dependencies where first needed. Finish with the completed entry point and any prerequisites for running it.
- Guide Steps 14B and 20B in manual batches with exact commands, expected results and checks. Review redacted results and any file changes before continuing. Use a named Cloudflare Tunnel for authenticated IOQS diagnostics after Step 14. Use a separate MCP hostname in Step 20. After Step 20, deploy to EC2 and transfer the verified local PostgreSQL data once, following the [deployment plan](docs/master_plan.md#20b-deploy-to-ec2-and-transfer-postgresql). Preserve production data on subsequent releases. Keep Steps 13–14 focused on editorial diagnostics for early IOQS access at 14B.
- After Step 20B verification, follow Steps 21–22 for optional AI HTML formatting, 25–26 for [background job monitoring](docs/spec.md#background-job-monitoring) and 27–28 for production scheduling. The numbering gap is intentional.
- When asked for job progress, including initial scheduled runs, query the relevant PostgreSQL job and items read-only. Use authorized worker logs or optional Redis telemetry for live detail. Separate confirmed progress from estimates and identify unavailable information.
- For testing steps, add tests and test-only fixtures directly to the repository. Run the relevant checks and report what passed, failed, or could not be verified. If application changes are needed, provide the fix in chat and rerun the checks after it is applied.
- Update progress when a step is completed. Record divergences and new decisions in the notes with the date, step, rationale, and impact on later work.

## Navigate and maintain the code

- Search [CODEBASE_MAP.json](CODEBASE_MAP.json) for relevant paths or declarations, then inspect the authoritative source and relevant callers or tests. Fall back to `rg --files` and `rg -n` if needed.
- The map covers only `.py` and `.html` under `src/`. Use static inspection and respect `.gitignore`. Check affected entries after code changes and validate map edits for duplicate keys, path scope and existence, and agreement with source declarations.
- Organize application code by feature under `src/`. Keep shared wiring, configuration, and diagnostics separate. Use the shared `pr()` helper for developer diagnostics in new or changed Python flows. Keep sensitive data and raw payloads out of diagnostics.
- Keep pages and HTMX fragments in the owning feature's `src/<feature>/templates/` directory. Extend shared Jinja2 wrappers from `src/core/templates/`. Use Tailwind CSS and daisyUI for styling, Alpine.js for local interactions and HTMX for server interactions. Keep feature logic out of shared wrappers.
- Use Python's built-in `venv` for local tooling and tests. Use Docker Compose for application runtime and integration checks.

## Current delivery scope

Deliver IOQS article ingestion, FastAPI context retrieval, and the stateless MCP article context tool. Return ranked chunks with traceable metadata and absolute article and chunk citation URLs. ChatGPT handles conversation and answer generation. Use the local manual ingestion trigger first. Keep production scheduling last, after the monitoring dashboard is verified.
