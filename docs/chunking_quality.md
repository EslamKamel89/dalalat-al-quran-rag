# Article chunking quality assessment · 2026-12-23

**8/10 overall.** The stored chunks cover the extracted text accurately. The main risks for readers are missing section context and quotations that start or end outside a retrieved chunk. Keep the [640-token budget and 64-token overlap target](chunking_experiment.md) as the comparison baseline until Arabic retrieval and citation tests establish the impact.

These are engineering judgments from a structural audit. Retrieval relevance, answer quality and citation usefulness remain unmeasured.

| Dimension | Rating | Evidence |
|---|---:|---|
| Engineering correctness | 9.5/10 | Every chunk matched its source slice. No uncovered non-whitespace text or recorded budget overruns. |
| Semantic quality | 6.5/10 | Sparse section metadata and partial quotations warrant retrieval tests. |
| Text preservation, offsets and token compliance | 10/10 each | All 265 indexed articles passed the checks below. |
| Size utilization and passage endings | 9/10 each | Average input used 86.01% of the budget. 98.91% of chunks ended at a passage boundary. |
| Overlap, quotation integrity and standalone readability | 7/10 each | Repeated text can restore context or introduce a quotation fragment. |
| Section awareness | 5/10 | Only six articles had any chunk with section metadata. |

## Snapshot and scope

Local job 1 ran `chunk_only`. Job 2 ran `full` and activated the existing generations. This audit covered the active generations of 265 indexed articles out of 280 mirrored articles. The other 15 had no indexable body. The reference implementation was `8a86f00`.

| Measurement | Observed |
|---|---:|
| Extracted passages / stored chunks | 28,585 / 6,406 |
| Source slice mismatches / uncovered non-whitespace gaps, including article ends | 0 / 0 |
| Starts inside a non-whitespace word / ends inside a passage | 0 / 70 |
| Chunks overlapping their predecessor / starts inside a passage | 6,001 / 5,700 |
| Stored input tokens, minimum / mean / median / maximum | 66 / 550.45 / 576 / 640 |
| Chunks with a section / without one | 252 / 6,154 |
| Bodies under 50 / under 100 characters | 7 / 18 |
| Verified heading-only chunks | 12 |

Coverage starts at the readable text extracted from stored cleaned HTML. The [earlier 20-article audit](chunking_experiment.md#cleaning-and-passage-extraction-audit) separately examined cleaning. Token statistics use the stored count for the [full embedding input](../src/articles/services/tokenization.py#L22), including title and optional section.

## Regression examples

Locate cases by **IOQS upstream ID** and the quoted text. Chunk IDs refer to this database snapshot. Indices are zero-based within a generation. Ranges are character offsets in extracted text with the end excluded. Preserve the surrounding passages when constructing fixtures. Source edits and different token budgets can move boundaries.

### Implicit headings

IOQS **64**, chunks **5, 7 and 8** (indices 2, 4 and 5), all have empty section metadata.

- Chunk 5 contains «أولًا: الفرق الجوهري بين «منه» و«فيه»» within the body.
- Chunk 7 ends with «ثانيًا: سياق سورة آل عمران يحدد طرفي علاقة التشابه». Chunk 8 repeats that line in its overlap before the explanation.

For the [archived cleaning evaluation](archive/steps_13_14.md), compare heading enhancement off and on. Ask «ما الفرق بين منه وفيه؟» and check whether the returned passage contains the explanation and cites the correct section. Count a missing section as a review signal. Some passages have no heading by design.

### Quranic quotation boundaries

Count the opening and closing marks `﴿` and `﴾` separately in each stored body and again after excluding its overlap with the previous chunk. Equal counts alone cannot prove a quotation is intact.

| Stored body | Newly introduced text | Chunks |
|---|---|---:|
| Unequal | Equal | 861 |
| Unequal | Unequal | 26 |
| Equal | Unequal | 2 |
| Equal | Equal | 5,517 |

Overall, **887** stored bodies and **28** newly introduced portions had unequal counts. The 861 overlap cases account for 97.07% of the 887. These cases overlap other categories in this report.

| IOQS ID | Chunk ID (index) | Source range | Observation and test |
|---:|---|---|---|
| 64 | 9 (6) | [3796, 4539) | Starts with «مُتَشَابِهَاتٌ﴾، ثم تابع». The previous chunk ends at 3860. Removing the repeated prefix changes opening/closing counts from 2/3 to 1/1. Check whether a different overlap start avoids the fragment. |
| 64 | 13 (10), 14 (11) | [6336, 7041), [6975, 7777) | Chunk 13 ends with «وَهُدًى». The new text in 14 continues with «وَرَحْمَةً لِّقَوْمٍ يُؤْمِنُونَ﴾». Both remain unbalanced after overlap removal. Check continuity across the split and whether the citation can show the full quotation. |
| 607 | 5530 (33) | [16383, 17126) | Overlap supplies the opening mark. Counts change from 1/1 to 0/1 at offset 16450. Preserve this useful context when testing shorter overlaps. |
| 622 | 6203 (62) | [29665, 30225) | Counts change from 2/2 to 1/2 at offset 29733. Check that a change preserves the opening in the repeated prefix. |

**Source controls.** The complete extracted articles for IOQS **324** (17 opening, 18 closing) and **340** (150 opening, 149 closing) already have unequal counts. Inspect chunks 152 and 232 respectively. Preserve the original characters and distinguish source imbalance from a split introduced by chunking.

### Introductions at the end of a chunk

551 non-final chunks ended with a colon. Of 81 chunks ending with the exact phrase «قال تعالى:», **78 repeated the phrase in the next chunk**. The three exceptions below all precede a nearly full input. A colon alone is weak evidence of a problem.

| IOQS ID | Chunk IDs | Indices | Next input tokens | Evidence |
|---:|---|---|---:|---|
| 427 | 1625 → 1626 | 0 → 1 | 636 | First ends at 133. Next starts at 135 with «﴿يَٰٓأَيُّهَا ٱلَّذِينَ ءَامَنُوٓا۟». |
| 481 | 2733 → 2734 | 0 → 1 | 638 | First ends at 98. Next starts at 100 with «﴿وَمَا أَرْسَلْنَا». |
| 505 | 3226 → 3227 | 0 → 1 | 638 | First ends at 169. Next starts at 171 with «﴿الطَّلَاقُ مَرَّتَانِ». |
| 367 | 547 → 548 | 8 → 9 | 566 | Comparison case. Chunk 548 starts at 6246 before 547 ends at 6335, repeating the introduction before the verse. |

Check each side independently. Can a reader recover the introduction and the verse from the returned evidence? If testing a different split, measure the full prefixed input before carrying the introduction forward. Preserve both passages and the token cap.

### Heading-only chunks

IOQS **628**, local article **280**, chunk **6374** (index 0) contains only «المقال الثاني عشر من سلسلة الحج». The same text appears in its section metadata. Chunk 6375 is another heading. The first body follows the heading in 6376.

Use the [12 verified examples across six articles](heading_only_chunks.md) to cover nine opening headings, two interior headings and one final heading. Compare retrieval of the isolated heading with retrieval of the explanatory body. Include meaningful short verses as controls before considering a minimum length.

## Repeating the audit

1. Read active chunks with the [heading example query](heading_only_chunks.md#reproduce-and-evaluate). Remove the `WHERE c.content = c.section` filter and include `a.cleaned_html`, `c.section` and `c.token_count`. Group by article and order by chunk index.
2. Run [extract_passages](../src/ingestion/services/passages.py#L115) once per article. Join passage text using `PASSAGE_SEPARATOR`. Check `text[start:end] == content`, compare starts and ends with passage offsets, and check for non-whitespace before, between and after covered ranges. A mid-word start has non-whitespace characters on both sides.
3. Initialize `previous_end = 0` per article. Compare the full body with `text[max(start, previous_end):end]` for the bracket counts, then set `previous_end = end`. For an introduction, check whether the next range covers the entire phrase. Review [overlap selection](../src/ingestion/services/chunk_ranges.py#L109) when investigating differences.
4. Treat the counts as a dated baseline. On changed inputs, verify coverage, offsets, source order and token limits first. Compare the same Arabic queries, ranked evidence and citation ranges before deciding whether changed boundaries improve retrieval.

## Paragraph boundaries · 2026-12-25

The original assessment above describes stored generations. For new builds, [passage preparation](../src/ingestion/services/passage_splitting.py) keeps the lines of a single paragraph together, including internal `<br>` breaks. A paragraph can split only if its own embedding input, with title and section, exceeds the limit. [Range assembly](../src/ingestion/services/chunk_ranges.py) repeats only complete passages within the section. The default 64-token overlap is a ceiling. If the last passage cannot fit, the next chunk starts without overlap.

In article 64, generation 2, chunk 11 starts at character 4923 inside the paragraph at [4845, 5014). The in-memory run placed the full paragraph in [4845, 5396), starting with «ومن هنا يتبين» and using 442 tokens. Repacking earlier paragraphs can change subsequent chunk indices. Stored citations still refer to the original ranges.

### Read-only verification

Read active, complete article generations and their cleaned HTML in a read-only PostgreSQL transaction. Order by upstream ID. Shuffle row indices using Python `random.Random(642011)`, accepting a row only when its position, local ID and upstream ID each differ by more than one from every previously selected row. Stop at 50, then check the remaining rows separately. The sample is reproducible for this snapshot.

| Measurement | Random sample | All active articles including sample |
|---|---:|---:|
| Articles | 50 | 267 |
| Nonempty HTML paragraphs | 5,283 | 27,303 |
| Existing chunk slices verified | 1,218 | 6,482 |
| In-memory ranges | 1,118 | 5,952 |
| Ranges with overlap | 428 | 2,223 |
| Oversized paragraphs split | 8 | 49 |
| Splits inside paragraphs that fit | 0 | 0 |

Compare each stored slice and each proposed range with the reconstructed readable text. For each range verify progress, coverage, title and section formatting, tokenizer counts and overlap. Independently walk the HTML text nodes and locate paragraph boundaries by counting non-whitespace characters. Check the complete prefixed token count of every paragraph with an internal boundary. No coverage, offset or token violations were found. No development records were changed. The effect on retrieval quality remains unmeasured.

The [permanent tests](../src/articles/tests/ingestion/test_chunking.py) also check the fixed 20-article fixture. The new policy yields 370 ranges, 198,020 input tokens and 125 overlaps. The [original experiment](chunking_experiment.md) records the earlier word-based policy.
