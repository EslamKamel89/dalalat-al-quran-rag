---
name: verify-implementation
description: Close a manually applied implementation step in the Dalalat Al-Quran RAG project, execute its paired testing step, and reconcile the source map and docs. Use when the user confirms the latest implementation handoff was applied and asks to continue the approved plan.
---

# Verify an implementation handoff

## 1. Identify the pair and record the handoff

- Read `AGENTS.md`, `docs/master_plan.md`, and `docs/progress.md`. Use `docs/spec.md` for required behavior and `docs/data_api_ssot.md` for IOQS contract evidence when relevant.
- Match the user's confirmation to the active odd-numbered implementation step and the immediately following even-numbered testing step. Verify earlier pairs are complete and inspect the working tree, including untracked files. Search `CODEBASE_MAP.json` for relevant paths or symbols, then inspect source, callers, and existing tests. Use `rg` for gaps.
- If the confirmed handoff is present, mark the implementation row complete with the actual completion date in YYYY-MM-DD and record the manual handoff as applied. Keep testing results in the paired row. If the step is ambiguous or expected work is missing, surface the discrepancy before recording completion.

## 2. Implement and run the paired tests

- Translate the paired plan step and applicable spec requirements into checks. Add or update tests and test-only fixtures directly in the repository. Cover the normal path and the failure modes introduced by the change through the closest available entry points.
- Keep tests with the feature that owns them, under that feature's `tests/` directory. Group them by the area they cover. For example, place core configuration tests in `src/core/tests/config/`. Configure automatic discovery across all feature test directories from the repository root.
- Run the entire automated suite from the repository root with `.venv/bin/python -m pytest`. Verify it discovers and runs all feature suites in one invocation, including the new tests.
- Use Python's built-in `venv` for local tooling and tests. The suite must run without per-test manual setup, separate commands, live credentials, or prestarted services. Use deterministic substitutes for IOQS and OpenAI embeddings. If a required automated check needs real services, manage disposable Docker Compose services, readiness, isolated state, and teardown from the same command or its fixtures.
- Record any plan-required live smoke or acceptance check that depends on external access, such as ChatGPT MCP verification, separately from the automated suite. Use available access and report specific blockers. Do not make these checks prerequisites for running the suite. Keep secrets and raw payloads out of diagnostics and reports.
- Run the full suite using the single documented command. For failures, fix test or fixture defects directly. If application code needs a fix, provide exact target paths and edits in chat in dependency order. Let the user apply them and rerun the full suite after confirmation. Preserve existing workspace changes.
- Record what passed, failed, or could not run and why. Mark the testing row complete and date it only after required verification passes. Keep an incomplete row open with its precise blocker. Stop at this pair. Production scheduling follows MCP and ChatGPT verification.

## 3. Reconcile the source map

- Check `CODEBASE_MAP.json` against the source after the test attempt. Reconcile affected entries for changed, new, moved, or deleted files, including untracked eligible source. Index only non-ignored `.py` and `.html` files under `src/`. Apply the same map scope and spec rules to feature-local tests and fixtures. Initialize a missing map only when requested.
- Follow the schema in spec section 11.1. Use static inspection, such as Python AST, for Python declarations and inspect HTML for its responsibility. Preserve unaffected entries and formatting. Parse the map with duplicate-key detection, verify every value is a metadata object and every path is normalized, in scope, and exists, and check changed metadata against source.

## 4. Reconcile docs and report

- Keep `docs/progress.md` current with both step numbers, status, dates, and verification evidence or blockers. Record divergences and decisions in Notes with the date, step, change, rationale, and impact on later steps or spec requirements.
- Review the other files under `docs/` for inaccuracies introduced by the handoff. Update the spec only to reflect approved behavior, the master plan only for approved changes to scope or order, and the IOQS observations only with verified upstream evidence. Keep unrelated edits intact.
- Review the final diff. Report the implementation and testing statuses, the exact full-suite command and its outcome, any separate acceptance checks, map and docs changes, and any unresolved blocker or manual fix.
