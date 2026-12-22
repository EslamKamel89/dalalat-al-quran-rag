---
name: batch-lesson
description: Teach project structure through the files in the previous unstaged batch. Explain their responsibilities, callers and dependencies in a concise written lesson. Use when the user wants files in reading order, line numbers and real code snippets. For spoken walkthroughs use walk-unstaged.
---

Keep the review read-only. From the repository root, run `git diff --name-status` and `git ls-files --others --exclude-standard`. Exclude documentation and testing material everywhere, including maps, documentation generators, fixtures, snapshots and test tooling. Skip secrets and the skill itself.

Use the conversation or batch handoff to isolate the previous batch, down to individual hunks when needed. If no batch boundary is available, briefly state that you are using the current eligible unstaged and untracked changes as the scope. Omit known unrelated work.

Inspect `git diff -- path` against the index and read new files directly. Ignore staged changes even in partially staged files. Verify locations with `nl -ba`. For deleted code use `git show :path | nl -ba` and label those lines as index lines. If nothing qualifies, say so and stop.

Use the diff to select files and locate review lines. Read each file in context, including unchanged code. Use CODEBASE_MAP.json for navigation where applicable, then verify connections in source. Follow relevant callers and dependencies outside the batch as needed. Mention those files only as lesson context. Identify planned or missing connections explicitly.

Return two concise sections.

## Review order

List every in-scope file in a numbered list, starting with the first in-scope file reached from the feature entry point and following calls into helpers. Group independent flows separately. Give each repository-relative path, verified line ranges, function or block name and one short sentence on what to look for. Link current locations to the local file at the first relevant line.

## Mini-lesson

Start with the feature’s purpose, its entry point and what triggers it. Trace one small example through the project in review order. For each reviewed file, explain why it lives in that directory, what responsibility it owns, who calls it, and where its output or side effect goes. Name the actual functions and show how data crosses file boundaries.

Use short, exact project snippets with language-tagged fences and verified file and line references. Choose excerpts that reveal how components work together, even when the clearest example is unchanged code. Explain each snippet in the context of the running example. Distinguish illustrative values from observed results.

Keep the batch changes to a brief note where they help explain a file’s role. Skip the hunk-by-hunk recap. Close with a navigation tip that tells the reader where to look for a related behavior and why.
