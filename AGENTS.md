# Repository instructions

**Rule 1 — Simplicity comes first.** Choose the smallest implementation that supports the normal workflow and protects access and committed data. Defer rare conflicts to manual repair. Avoid speculative infrastructure, schema changes and automation. Raise only blocking decisions or serious risks.

## Project references

- [Project specification](docs/spec.md) defines application behavior and engineering requirements.
- [Interactive ingestion map](docs/ingestion_map.html) shows the four phases, current entry points, typed signatures and source locations. At every batch and checkpoint review, including corrections, and after any other ingestion change, review the flow, status notes and function groups in `scripts/ingestion_map.py` and `scripts/ingestion_map.template.html`. Regenerate with `.venv/bin/python scripts/ingestion_map.py` and verify with `.venv/bin/python scripts/ingestion_map.py --check` before staging. Keep planned connections distinct from implemented calls.
- [Approved master plan](docs/master_plan.md) defines the order and scope of implementation and testing.
- [Progress tracker](docs/progress.md) records step status, completion dates, verification, and approved divergences.
- [Open issues](docs/current_step_issues.md) tracks unresolved findings for the current step only.
- [IOQS API observations](docs/data_api_ssot.md) documents the upstream article endpoint and observed responses.

## Work through the plan

- Read [open issues](docs/current_step_issues.md) before each step and checkpoint. Maintain the file directly during implementation, review, testing and operations. Record every issue when found. After verifying a fix, remove its entry. Keep open entries across checkpoints within the same step. Open issues block completion and advancement. The sole Step 7 exception is unverified IOQS inventory authority. Keep it documented in project progress and the API observations without blocking Step 7 closure or entry into Step 8. After completing the step, reset the file to its reusable heading and instructions.

- Check the plan and progress tracker before beginning a step. Test every feature within its step. Do not close the step or start the next until all required checks pass and results are recorded.

## Required formatting

After every code change, including tests and corrections, run [Black on the full Python codebase](commands.md#format-the-full-python-codebase) with `black .` from the repository root. Format before regenerating maps, running verification or handing off for review. Repeat after any further code edits. Review the formatting diff and preserve unrelated work and the Git index.

## Checkpoint workflow

Use two discussions sequentially in the same checkout. The user branches the conversation from the main discussion for one checkpoint. The Git index holds accepted work across checkpoints. Only the main discussion may stage or commit.

### Main discussion

1. Keep project context, plan the step and define the next checkpoint’s scope, entry point and acceptance checks. Inspect staged, unstaged and untracked work. Establish the index as the checkpoint baseline and identify any unrelated changes to preserve.
2. When the user returns for review, independently compare the implementation with the checkpoint requirements. Read `git diff`, inspect files listed by `git ls-files --others --exclude-standard` and check `git diff --cached` for changes to the baseline. Check affected callers, maps and relevant existing tests. Summarize findings and resolve corrections through the same batch workflow before acceptance.
3. Maintain project documentation, progress and lasting decisions. Adapt the next checkpoint to the reviewed implementation. When asked to stage, stage only reviewed work. Use `git add -A` from the repository root only if all changes belong to the review. Verify the staged diff and confirm no checkpoint changes remain unstaged or untracked.
4. When requested, add tests and test-only fixtures directly for the accumulated uncommitted work, typically after two or three related checkpoints. Run new and relevant existing checks, including integration and regression checks as appropriate. Report passes, failures and verification gaps. Route application fixes through the temporary discussion and rerun affected checks after review. Complete full coverage before closing the current step.
5. Commit only on explicit request after reviewing the complete staged changes, including tests and documentation. Never include unrelated work.

### Temporary discussion

- Implement the assigned checkpoint directly in the repository, one focused batch at a time. Leave changes unstaged and new files untracked. Never stage, commit, reset or restore work.
- Aim for one coherent behavior that takes about 5–15 minutes to read, often 50–120 changed lines across 1–3 files. Keep related helpers together and split complex decisions into smaller batches. These are guidelines, not quotas.
- After each batch, run feasible lightweight checks and give a short reading guide with exact paths and locations in call order, key decisions, checks and unfinished work. Pause for the user to read, discuss, edit and confirm before continuing. Reinspect the actual files and callers, preserve user edits and adapt the next batch. Handle corrections the same way.
- At checkpoint end, run relevant existing tests where feasible. Give the user a short handoff for the main discussion covering significant decisions and rationale, deviations, checks and unresolved concerns. Keep findings in the shared open issues file. The user can then discard the temporary discussion.

### Implementation order

- [Step 10 Part A](docs/step_10/step_10_spec.md#scope-and-delivery) is autonomous. Use the approved mockups and static templates first without intermediate approval pauses. Connect public search and article data in Part B under the normal batch workflow.

- For each new HTML page, first write the complete styled static template directly under `src/<feature>/templates/screens/`. Use representative examples without HTMX, Alpine.js or live data. Pause for user review, inspect the actual template and preserve markup, styling and user edits during integration in the same checkpoint. Follow the [page workflow](docs/spec.md#html-pages-and-feature-ownership).
- In every future code checkpoint, include concise inline comments with realistic, fictional examples that trace data through the key operations. Place each example beside the code it explains. Show inputs, the decision or transformation and the resulting values using the actual variable names. Keep examples consistent across calls and avoid sensitive data, raw payloads and comments that merely repeat the code.
- Start with the feature entry point. Explain what calls it, give a short example, and sketch the flow with numbered `TODO` comments in execution order. Work through each TODO from top to bottom, following new calls down to their leaves before moving to the next TODO. Introduce dependencies where first needed. Finish with the completed entry point and any prerequisites for running it.

### Operations and progress

- Guide the Step 11 ChatGPT connection and Step 12 deployment in manual batches with exact commands, expected results and checks. Review redacted results and file changes before continuing. Use the permanent public hostname for ChatGPT and citations across the EC2 cutover with path-specific protection for the dashboard and management endpoints.
- Complete [EC2 deployment](docs/master_plan.md#12-prepare-production-and-deploy-to-aws-ec2) before [ChatGPT Store publication](docs/step_13/checkpoints.md). Evaluate AI-assisted cleaning and retrieval in Step 14. Initialize EC2 with migrations and the system seeder only, leave fresh ingestion to the operator, preserve production data on later releases and verify the direct MCP connection and passage citations on the new host.
- Report job progress only from read-only queries against existing PostgreSQL records, including initial scheduled runs. Show all supported safe details and identify unknowns. Add no monitoring columns or tables. Check Docker Compose separately for process availability.
- Update progress when a step is completed. Record divergences and new decisions in the notes with the date, step, rationale, and impact on later work.

## Navigate and maintain the code

- Search [CODEBASE_MAP.json](CODEBASE_MAP.json) for relevant paths or declarations, then inspect the authoritative source and relevant callers or tests. Fall back to `rg --files` and `rg -n` if needed.
- The map covers only `.py` and `.html` under `src/`. Use static inspection and respect `.gitignore`. Check affected entries after code changes and validate map edits for duplicate keys, path scope and existence, and agreement with source declarations.
- The only file allowed directly under `src/<feature>/` is `__init__.py`. Place every other file in a subdirectory that reflects its role, such as `routes/`, `services/`, `models/` or `tests/`.
- Organize application code by feature under `src/`. Keep shared wiring, configuration, and diagnostics separate. Use the shared `pr()` helper for developer diagnostics in new or changed Python flows. Keep sensitive data and raw payloads out of diagnostics.
- Every `src/<feature>/templates/` directory contains `layouts/` for inherited shells, `screens/` for full pages, `partials/` for HTMX response fragments and `components/` for reusable includes and macros. Keep the template root free of HTML files. Extend shared Jinja2 wrappers from `src/core/templates/layouts/`. Use one shared daisyUI theme for every layout, page and fragment. Step 10 Part A replaces emerald with the [approved purple palette](docs/step_10/step_10_spec.md#shared-design-and-access). Use daisyUI components and semantic colors such as `btn-primary`, `bg-base-100`, `text-base-content` and `alert-error`. Use Tailwind utilities for spacing, layout, sizing and responsiveness. Keep theme selection in `src/core/templates/layouts/base.html`. Avoid hardcoded colors, named palette utilities and per-page theme overrides. Never write CSS in templates, including style blocks or inline style attributes. Keep frontend sources in `assets/` and browser-ready files under `src/static/{css,js,fonts,images}/`. Load shared assets in the base layout. Use Alpine.js for local interactions and HTMX for server interactions. Keep feature logic out of shared wrappers.
- Use Python's built-in `venv` for local tooling and tests. Use Docker Compose for application runtime and integration checks.

## Current delivery scope

Deliver IOQS article ingestion, FastAPI context retrieval, and the stateless MCP article context tool. In Step 11, establish the permanent hostname, finish the server and register a private custom MCP connection. Test Arabic answers and citations privately on desktop and mobile. Deploy to AWS EC2 in Step 12. In Step 13, submit for OpenAI review, publish to the ChatGPT Store after approval and share with the IOQS team and community. Step 14 covers AI-assisted HTML cleaning. Return ranked chunks with traceable metadata and absolute passage citation URLs. Preserve direct article pages and link to the original article from the reader. ChatGPT handles conversation and answer generation. Use the local manual ingestion trigger first. Production scheduling is deferred beyond this release.
