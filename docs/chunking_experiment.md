# IOQS article chunking experiment · 2026-12-18

See the [full-corpus quality assessment and regression examples](chunking_quality.md) for the 2026-12-23 results on 265 indexed articles.

Use **640 tokens per embedding input** with a **64-token target overlap** as the initial article configuration. Compared with 512/64, the simulation produced 139 fewer chunks (25.9%), used 17,367 fewer embedding tokens (7.4%) and kept 4.9 percentage points more adjacent passages together. Only two passages required splitting, down from twelve.

768/64 used even fewer tokens and kept more neighbors together. We chose 640/64 to keep individual citations more focused pending retrieval evaluation. At 640 tokens, raising overlap from 32 to 64 improved adjacency by 2.7 points at a cost of 13,554 extra input tokens.

## Sample and method

The [saved sample](ioqs_articles_sample.json) contains 20 unique articles fetched on 2026-12-18 with one article per request. For positions 1 through 20, multiply by 377/20 and round to the nearest integer, rounding halves up. This selects pages 19 through 377 at nearly equal intervals. The JSON metadata records every page. The sample spans inventory positions and may not represent every topic or format.

1. Run the project HTML cleaner and passage extractor on each description. Reconstruct readable text with two newlines between passages. Check every passage against its end-exclusive character offsets.
2. Count ordinary tokens with tiktoken 0.14.0 and `cl100k_base`. Prefix the article name with `عنوان المقال: ` and, when present, put the heading on the next line after `القسم: `. Separate the prefix from content by a blank line. Count the entire assembled string for each budget check.
3. Start a new group at each explicit heading or article boundary. Greedily pack complete passages in order. Split oversized passages at word boundaries. Carry a suffix of whole words up to the overlap target when it fits. Never overlap across groups.
4. Check the final token limit and coverage of non-whitespace text. Adjacency measures the share of neighboring passage pairs in the same group that appear together in full in at least one chunk. The 1,865 passages formed 35 groups and 1,830 eligible pairs.

## Passage lengths in tokens

| Input | Median | P90 | P95 | P99 | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Readable passage | 65 | 201 | 258 | 377 | 787 |
| Prefix alone | 69 | 101 | 101 | 119 | 164 |
| Passage with prefix | 131 | 273 | 326 | 467 | 811 |

## Simulated results

Oversized passages exceed the limit individually with their prefix. Total tokens include repeated prefixes and overlap. All configurations passed the simulated budget and coverage checks.

| Limit | Overlap target | Oversized passages | Chunks | Total input tokens | Adjacency |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 384 | 64 | 48 | 829 | 269,313 | 73.4% |
| 512 | 0 | 12 | 473 | 199,977 | 76.2% |
| 512 | 32 | 12 | 504 | 215,540 | 80.1% |
| 512 | 64 | 12 | 536 | 234,242 | 83.2% |
| 512 | 96 | 12 | 587 | 257,679 | 85.1% |
| 640 | 32 | 2 | 373 | 203,321 | 85.4% |
| **640** | **64** | **2** | **397** | **216,875** | **88.1%** |
| 768 | 64 | 1 | 315 | 206,658 | 90.7% |

## Cleaning and passage extraction audit

On 2026-12-18 the production cleaning and passage extraction functions processed the same 20 saved articles. All 20 preserved the ordered sequence of non-whitespace characters from original HTML text through sanitization and extraction. Cleaning twice produced the same HTML in all cases. All 1,865 passage offsets reproduced their text in the readable representation. All 32 Arabic end-of-ayah characters survived. No passage contained unequal counts of opening and closing Quranic quotation brackets. These checks cannot establish semantic completeness, correct spacing or retrieval quality.

| Finding | Evidence from the sample | Potential effect |
| --- | --- | --- |
| Implicit headings | Only article 615 used explicit headings. Just 77 of 1,865 passages had a section (4.13%). Across 14 articles, 99 short passages matched Arabic section markers. A separate formatting check found 229 short emphasized paragraphs across 14 articles. | Chunk boundaries may cross topics. Candidate counts can overlap and include emphasized quotations. |
| Fragmented phrases | 38 single-word passages across 12 articles and 54 passages shorter than 10 characters across 13. Article 165 splits «الحمض النووي» across two divs. | A chunk boundary can separate words that belong together. Short passages can also be intentional. |
| Introductory lines | 82 passages of at most 20 characters ended with a colon across 15 articles, including «قال تعالى:». | An introduction can become detached from its quotation or explanation. |
| List context | Article 184 retained all 10 list items in HTML. Their nested paragraphs yielded paragraph metadata without list ancestry. | Numbering and argument order may be unclear in retrieved text. |
| Heading hierarchy | Article 615 had nine h1 and six h2 headings. The extractor keeps only the current heading. | A subsection can lose its parent context. |
| Inline direction | Unwrapping spans dropped 1,171 nonempty LTR wrappers across 13 articles. Fifteen contained Latin letters or Western digits. | Mixed-direction display needs visual review. No rendering defect was confirmed by the text comparison. |

The classifier accepts any text containing a letter or number. Textual placeholders such as «قريباً» could pass this rule, although the sample showed no confirmed misclassification. Review mixed-direction rendering during the Step 12 production checks and revisit suspicious placeholders during the [archived cleaning audit](archive/steps_13_14.md). Keep the current cleaner and extractor for Step 7. Use these observations as evaluation cases for [optional HTML formatting](spec.md#optional-agent-based-html-formatting).

## Production chunker verification · 2026-12-19

The earlier production run recorded in [project progress](progress.md) reproduced the simulated 640/64 chunk and token totals. Checkpoint 9E repeated the measurement after switching to registry-driven tokenization. The table below reports the public `chunk_article()` output. The comparison across different budgets and adjacency percentages above remains a simulation.

The [corpus regression](../src/articles/tests/ingestion/test_chunking.py) resolves `openai-large-v1` from disposable PostgreSQL, cleans the saved descriptions and extracts passages. It calls the public chunker on identity-free drafts, reconstructs prefixes separately and recounts each full input using `cl100k_base`. No live article requests or embedding calls are needed.

| Measurement | Production result |
| --- | ---: |
| Unique articles | 20 |
| Readable passages | 1,865 |
| Groups delimited by headings and article boundaries | 35 |
| Chunks | 397 |
| Total embedding input tokens | 216,875 |
| Largest full input in tokens | 640 |
| Chunks starting before the previous end offset | 360 |
| Input or overlap budget violations | 0 |
| Readable-text offset mismatches | 0 |
| Explicit heading boundaries crossed | 0 |
| Gaps containing non-whitespace text | 0 |

To repeat with Docker available, run `.venv/bin/python -m pytest -q src/articles/tests/ingestion/test_chunking.py::test_saved_corpus` from the repository root. The test checks the exact totals and each invariant.

On 2026-12-19 the final Step 7 audit reproduced the production table. A separate [publication regression](../src/articles/tests/ingestion/test_vector_storage.py) passed the saved articles through FULL with fixture pagination and deterministic vectors. All 20 articles became INDEXED with 397 stored chunks after checking each citation against the cleaned source. This run measures ingestion correctness only.

## Limits and follow-up

The initial simulation preceded completion of the production chunker. Matching counts establish reproducibility on this sample. Retrieval relevance, semantic completeness and performance on the full inventory remain unmeasured. Step 8 adds independent [Arabic fixtures](../src/articles/tests/ingestion/test_chunking.py) for Word markup, adjacent spans, lists, repeated headings and long RTL passages. They compare production chunk text to known readable slices and recount prefixed inputs with the default 640/64 budget and 96/12 and 96/0 overrides.
