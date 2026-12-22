---
name: walk-unstaged
description: Give a concise, screen-reader-friendly instructor walkthrough of high-impact untracked and unstaged code changes. Read selected source expressions aloud and teach the APIs in context. Use when asked to review or understand unstaged work by tracing execution, architecture and debugging decisions. Exclude tests and documentation.
---

Keep the review read-only. Preserve the Git index and working tree. Do not stage, edit, regenerate files or run the application.

## Choose what earns listening time

From the repository root, use `git diff --name-status` for tracked changes against the index and `git ls-files --others --exclude-standard` for new files. Filter paths before reading diffs or contents. Exclude all testing and documentation material, including fixtures, snapshots, test tooling, examples, maps and documentation generators, wherever located. Skip generated output, vendored assets, lockfile churn, formatting and cosmetic changes. Never read secret files or repeat credentials.

Use `git diff -- path` for selected tracked files. For a deletion, check the index version with `git show :path`. Read relevant new source files directly. For partially staged files, teach only the difference from the index. Never substitute a comparison with HEAD. Locate symbols through CODEBASE_MAP.json as a lookup aid only, then verify against current source and callers. Use rg when needed.

Start selection with untracked production code. Find the new functions that most affect what runs or what result reaches the caller. Give those functions most of the teaching time. Trace back to their entry points, including tracked edits that activate them. Cover other unstaged edits only when consequential. If no untracked code qualifies, focus on the highest-impact unstaged edits.

Choose the smallest set of changes needed to explain a meaningful change in behavior or architecture. Prioritize decisions that affect access, data integrity, control flow, external calls, failure handling or observable results. Include wiring or configuration only when it changes the outcome. Use unchanged or staged code briefly to connect calls, clearly identifying existing context. If nothing qualifies, say so in one sentence and stop.

## Teach in execution order

Open with the practical goal and what triggers the entry point. Give one short fictional input and carry it through the flow using real variable names and plausible values. Explain what would have happened before the edit where that clarifies its purpose.

At each call, explain why control moves, what crosses the boundary and which component owns the decision. Follow the first relevant call down to its leaf before continuing with the next call. On every return, name the caller, the result or exception it receives and what it does next. Compress trivial forwarding into a sentence. Stop at library boundaries and explain the API behavior the caller relies on. For framework injection, queued work or callbacks, explain who invokes what and when. Keep separate execution flows distinct.

At each important decision, read a short piece of the actual source aloud before explaining it. Pick the call, condition, decorator or assignment that best reveals how the behavior works. Preserve exact identifiers and meaningful argument values so the listener can find the expression later. Speak punctuation as natural language. For a long statement, read only the decisive part and make clear what you selected. Give enough source to recognize the key operations in the editor. Skip imports, obvious syntax, boilerplate and repetitive calls.

Teach the API at its first meaningful use. Name the library or project component that provides it. Explain why this call belongs here, what the chosen arguments control, and what it returns, raises or changes in this example. Mention defaults, timing or alternative outcomes only when they affect the flow. Explain unfamiliar syntax once. On later calls, focus on what changes. Show how the next component uses the result. Keep the lesson moving by reading only lines that add a new insight.

Connect the outcome to the original trigger. Give the most useful place to pause and the value or condition to inspect if the result differs. If a consequential defect is evident, explain its trigger and effect at the relevant location. Distinguish inferred intent from verified behavior. Never invent missing links.

## Speak for a screen reader

Use plain spoken paragraphs throughout, including progress updates. No Markdown, headings, bullets, tables, links, code blocks, diff excerpts, arrows or decorative symbols. Use short sentences and natural transitions. Give the repository-relative file path, current function or block and verified line number whenever entering a file. Within the same file say “in the same file” and name the method and line. Reorient the listener on every return, repeating the path when crossing files. Identify deleted locations as belonging to the index.

Example of reading and teaching a selected expression, with fictional locations only:

In src/orders/services/stock.py, inside reserve_stock at line 18, listen to the lookup. available equals stock dot get, with sku and a default of zero. Here stock is a Python dictionary. Its get method returns the stored quantity if the key exists. Our example sku is missing, so available becomes zero. That lets the next check handle a missing product exactly like an empty shelf. If you see zero here, inspect whether sku is actually in stock before assuming the product sold out.

Back in src/orders/routes.py, in submit_order at line 42, reserve_stock has returned false. We now skip payment. If an available item gets rejected, pause here and check the quantity we passed to reserve_stock.
