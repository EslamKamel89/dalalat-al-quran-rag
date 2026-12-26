---
name: simplify-batch
description: Refactor the last batch of assistant-generated code directly in this repository. Use when asked to simplify implementation or database queries, improve readability or type safety, or split long files by responsibility. For explanation-only requests use simplify-code.
---

Simplicity comes first. Make the normal workflow easy to follow while preserving behavior, access controls and committed data. Keep clear code that already follows current guidance.

## Identify the batch

Use the latest implementation turn or handoff to identify the code you generated. Inspect `git diff`, `git diff --cached` and `git ls-files --others --exclude-standard` to distinguish it from the checkpoint baseline and unrelated work. Preserve user edits and the index. If the batch cannot be identified safely, ask for the missing scope.

Follow AGENTS.md. Locate affected declarations in CODEBASE_MAP.json and inspect the actual files, callers and relevant tests. Trace the normal path from the entry point before editing.

## Check official documentation on every run

Before editing or concluding that no changes are needed, identify the relevant runtime and dependency versions from project configuration, lockfiles or the installed environment. Look up current official documentation online for the language features, library and framework APIs, ORM operations and database queries used in the batch. Check applicable deprecation and migration guidance. Verify proposed replacements the same way.

Apply the latest stable recommended approach supported by the project’s versions while preserving behavior and data safety. When several approaches are recommended, choose the simplest. If the latest guidance requires an upgrade, use the best supported approach for the current version and flag the limitation. Do not upgrade dependencies as part of this refactor. If guidance cannot be verified, skip changes that depend on it, continue with independent work and report the gap.

## Simplify in place

- Prefer descriptive names, direct control flow and explicit data transformations. Remove unnecessary indirection, redundant branches and speculative abstractions. Choose the version a reader can understand most easily, even if it takes more lines.
- Check type safety on every run. Trace arguments and return values across callers, external inputs and database results. Fix missing or inaccurate annotations, unsafe assumptions about nullable values and overly broad types. Reuse existing project types and rely on inference for obvious local values. Narrow uncertain values with real checks before use. Avoid casts, `Any` or suppressions that hide mismatches.
- Add concise inline comments where the reason for a decision, constraint or query is hard to infer. Follow AGENTS.md for key transformations. Use a short fictional example with actual variable names to show the input, decision and result. Skip comments that repeat the code.
- Read each database query as a question. Make the selected data, joins, filters and ordering easy to see. Remove unnecessary complexity only after checking effects on nulls, duplicates, ordering and pagination. Preserve parameter binding, access filters, transaction boundaries and locking. Avoid introducing per-row queries or loading whole tables into memory.
- Inspect long files touched by the batch. When distinct responsibilities form cohesive groups, move them into clearly named files in the appropriate feature subdirectories. Keep closely related operations together. Skip splits driven solely by line count or that require circular imports or excessive back-and-forth. Update affected imports, callers and maps.
- Keep changes focused on the batch and necessary wiring. Preserve useful examples and align them with the simplified code. Follow the repository’s batch and checkpoint rules.

## Verify and report

Review the resulting diff and new files. Run the project’s configured type checker when available and report any remaining type-safety gaps. Run relevant checks and tests, including database integration checks when queries change. Follow repository map maintenance requirements. Leave changes unstaged and new files untracked.

Link to the official documentation checked and briefly state which recommendations you applied or confirmed, even if no code changed. Briefly summarize what became easier to follow, any file moves and their rationale, checks run and verification gaps. Include a short reading order with paths and lines. If no worthwhile simplification exists, say so.
