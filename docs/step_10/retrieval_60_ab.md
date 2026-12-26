# Retrieval limits on the 60-question benchmark

> **Subsequent decision** — [B24](../../commands.md#retrieval-settings) is now the default. The original baseline used 24 candidates, 6 passages, 2 per article, 4,000 tokens and minimum similarity 0.35. All results retain their original labels.

25 December 2026 · Step 10B.2 · [Questions and fixed answer keys](retrieval_60.md) · [All results by question and profile](retrieval_60_ab.csv)

**B recovered complete evidence for 54 of 60 questions, seven more than Current. All three configurations had the same first result for every question.** B required 78.4% more stored tokens. A recovered four additional answers at 42.9% more tokens. Neither experiment improved coverage within the first five results.

## Validation on different articles

The [held-out report](retrieval_b24_validation.md) and [80 paired records](retrieval_b24_validation.csv) compare Current with B24 on 20 different articles and 20 unrelated questions. All limits stayed fixed during validation.

| Outcome | Original Current | Original B24 | New Current | New B24 |
| --- | ---: | ---: | ---: | ---: |
| Complete evidence | 47/60 | 54/60 | 48/60 | 52/60 |
| First passage sufficient | 31/60 | 31/60 | 34/60 | 34/60 |
| Mean stored tokens | 3,421 | 5,996 | 3,377 | 5,812 |
| Unrelated queries returning passages | Untested | Untested | 0/20 | 0/20 |

The new sample showed four gains and no losses in complete support, compared with seven gains on the original sample. B24 reached 86.7% on the new questions while using 72.1% more stored context than Current. Two recoveries required reading beyond the fifth result. The first passage remained identical. The control set includes a near miss at 0.349706, so it provides no basis for lowering the floor. Defaults remain unchanged.

## Configurations and outcome

| Setting or measure | Current | A | B |
| --- | ---: | ---: | ---: |
| Eligible candidates | 24 | 24 | 48 |
| Maximum passages | 6 | 6 | 8 |
| Maximum per article | 2 | 3 | 3 |
| Token budget | 4,000 | 5,600 | 6,800 |
| Minimum cosine similarity | 0.35 | 0.35 | 0.35 |
| Reference in candidate pool | 49 | 49 | 55 |
| Reference in final selection | 26 | 33 | 38 |
| Expected article in final selection | 50 | 50 | 53 |
| Complete evidence | 47 (78.3%) | 51 (85.0%) | 54 (90.0%) |
| Partial evidence | 6 | 4 | 3 |
| No useful evidence | 7 | 5 | 3 |
| Weighted grade out of 10 | 7.25 | 7.46 | 7.67 |
| Passages returned | 240 | 340 | 432 |
| Mean passages per question | 4.00 | 5.67 | 7.20 |
| Stored tokens returned | 205,243 | 293,274 | 366,166 |
| Mean stored tokens per question | 3,421 | 4,888 | 6,103 |

Token counts include the stored title and section allowance. They measure retrieved context, not billed chat tokens, query embedding charges or response latency.

## How far a reader must go

Cumulative questions with sufficient evidence by position. When two passages are needed, the later one determines the position. A dash means the configuration cannot return that many passages.

| Position | Current | A | B |
| ---: | ---: | ---: | ---: |
| 1 | 31 | 31 | 31 |
| 2 | 41 | 41 | 41 |
| 3 | 44 | 43 | 43 |
| 4 | 46 | 46 | 46 |
| 5 | 47 | 47 | 47 |
| 6 | 47 | 51 | 51 |
| 7 | — | — | 52 |
| 8 | — | — | 54 |

Q16 improved within three positions. Q13 and Q34 each moved from third to fourth because the extra same-article slot admitted an earlier candidate. Q20 moved from fifth to sixth. No previously complete answer lost all its supporting evidence.

## Review of the 13 incomplete baseline questions

Numbers are selected positions with sufficient evidence. A plus joins two necessary passages. IDs identify the supporting text in the [CSV](retrieval_60_ab.csv).

| ID | Current | A | B | Evidence review |
| --- | --- | --- | --- | --- |
| Q03 | Miss | Miss | Miss | No explanation of withholding or exhausting resources. |
| Q08 | Miss | Miss | 8 | 24164 explains how giving can be used to gain influence. |
| Q12 | Partial | Partial | Partial | The third function, guarding the private relationship, remains unexplained. |
| Q14 | Miss | 6 | 6 | 24825 describes an indefinite nominal relationship stripped of its substance, in the context of الإيلاء. An alternative source answers the general question. |
| Q15 | Partial | Partial | Partial | Ownership during the contract is addressed, separation is not. |
| Q16 | Partial | 3 | 3 | 23113 distinguishes cosmic submission from moral choice. |
| Q23 | Miss | Miss | Miss | All selections empty. |
| Q26 | Partial | Partial | 7 | 25788 explicitly gives the 13-year calculation. |
| Q39 | Miss | Miss | Miss | No direct link from the messengers’ clarification to loss of the excuse at judgment. |
| Q40 | Miss | Miss | Partial | 24443 challenges arbitrary objects for واتقى but does not directly analyze لعلكم تتقون. |
| Q41 | Miss | Partial | 8 | A adds a general account of prevention. B adds 26330 connecting القصاص to protecting life and stopping continued aggression. |
| Q49 | Partial | 3 + 6 | 3 + 6 | 26127 explains restoring the pilgrim’s capacity. 26342 explains completing missed fasting units after illness. |
| Q58 | Partial | 6 | 6 | 24719 explicitly distinguishes hunting from eating the meat. |

The gains depend partly on interpretation. Q14 and Q41 credit equivalent explanations outside the target article. If both were treated as partial, complete coverage would be 50/60 for A and 52/60 for B. Q49 follows the original rule allowing two complementary passages.

## What drove the gain?

A diagnostic replay kept B’s selection limits and restricted the input to its first 24 candidates. This **B24** check recovered the same 54 answers, 38 exact references and 31 first-position answers. Candidates 25–48 contributed nine extra selected passages on Q06, Q19, Q31, Q32 and Q50. None supplied a newly credited answer. B24 returned 423 passages and 359,752 stored tokens in total.

The larger final selection explains the observed gain over Current. The comparison cannot separate the effect of the passage count, article cap and token budget individually. Keep Current for a short reading experience. The [follow-up validation](#validation-on-different-articles) supports B24 for broader coverage, with a substantial context cost. No application settings changed.

## Method

The 60 Arabic questions were replayed in the original order through [search_candidates](../../src/retrieval/services/search.py) with retrieval v1 and model 2. The sampled active generation IDs matched the benchmark. Each question was embedded once. PostgreSQL ran read-only. The first 24 or all 48 ordered candidates were passed to [select_passages](../../src/retrieval/services/selection.py) using the limits above. The 24-candidate prefixes and Current selections reproduced all 60 original ordered ID lists.

Existing evidence judgments were carried forward by chunk ID. Added passages for incomplete answers and changes affecting evidence positions were reviewed against the fixed keys. The original 0–4 scale was reused, with ranks beyond six treated like other late support. The weighted score is total points divided by 240, multiplied by ten. The CSV joins to the [original questions](retrieval_60.csv) by ID. Positions start at one. Ordered ID and score fields are space-separated. Empty ranks indicate absence.

These are paired judgments by the same evaluator on the same answerable sample that motivated the experiments. They do not establish performance on unseen questions, false-positive rates, or generated answer quality.
