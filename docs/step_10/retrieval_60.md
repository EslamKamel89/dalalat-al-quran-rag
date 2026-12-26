# How often did retrieval find the answer?

> **Subsequent decision** — [B24](../../commands.md#retrieval-settings) is now the default. The original baseline used 24 candidates, 6 passages, 2 per article, 4,000 tokens and minimum similarity 0.35. All results retain their original labels.

25 December 2026 · Step 10B.2 · [Question-level data](retrieval_60.csv) · [Earlier eight-question check](progress.md#corpus-evaluation)

**47 of 60 questions (78.3%) had enough evidence in the returned passages. Only 31 (51.7%) had it in the first passage.** Six had partial support and seven lacked usable support. One of those seven returned nothing. The biggest practical difference was whether readers looked beyond the first card. Doing so recovered 16 answers.

These are judgments about what the articles say. The answer keys summarize the authors’ interpretations and do not establish religious or historical facts. This run measures retrieval only. It did not generate or grade ChatGPT answers.

## Scorecard

| Points | Evidence needed for this grade | Questions | Share |
| ---: | --- | ---: | ---: |
| 4 | First passage gives the complete answer | 31 | 51.7% |
| 3 | First sufficient single passage is second or third | 12 | 20.0% |
| 2 | Answer appears later or needs two passages together | 4 | 6.7% |
| 1 | Useful but incomplete evidence | 6 | 10.0% |
| 0 | Missing, unrelated or only a heading | 7 | 11.7% |

**Mean grade 2.90 out of 4** (174 of 240 points). Grades reward early, self-contained evidence. This is a descriptive scale, separate from the model’s cosine similarity. Shares are rounded.

| Retrieval check | At rank 1 | Anywhere in returned passages |
| --- | ---: | ---: |
| Sampled article | 38/60 | 50/60 |
| Exact reference chunk | 15/60 | 26/60 |
| Sufficient answer evidence | 31/60 | 47/60 |

An article match overstated performance on Q08, Q16, Q41, Q49 and Q58. It also missed useful answers in other articles on Q24 and Q48. Exact chunk matching alone would have missed 21 supported answers, including overlapping passages. Across 60 questions the service returned 240 passages and 205,243 stored tokens, averaging 4 passages and 3,421 tokens per question.

### Question ranking by grade

Questions with equal grades are tied. Links open the corresponding article’s three question records.

- **4/4** — [Q01](#article-619), [Q02](#article-619), [Q04](#article-591), [Q05](#article-591), [Q07](#article-449), [Q10](#article-370), [Q11](#article-370), [Q17](#article-364), [Q18](#article-364), [Q19](#article-474), [Q24](#article-622), [Q25](#article-560), [Q27](#article-560), [Q28](#article-580), [Q30](#article-580), [Q31](#article-471), [Q33](#article-471), [Q36](#article-379), [Q37](#article-400), [Q38](#article-400), [Q43](#article-461), [Q44](#article-461), [Q45](#article-461), [Q46](#article-463), [Q48](#article-463), [Q51](#article-587), [Q52](#article-498), [Q53](#article-498), [Q55](#article-339), [Q56](#article-339), [Q59](#article-485)
- **3/4** — [Q13](#article-525), [Q22](#article-622), [Q29](#article-580), [Q32](#article-471), [Q34](#article-379), [Q35](#article-379), [Q42](#article-601), [Q47](#article-463), [Q50](#article-587), [Q54](#article-498), [Q57](#article-339), [Q60](#article-485)
- **2/4** — [Q06](#article-591), [Q09](#article-449), [Q20](#article-474), [Q21](#article-474)
- **1/4** — [Q12](#article-370), [Q15](#article-525), [Q16](#article-364), [Q26](#article-560), [Q49](#article-587), [Q58](#article-485)
- **0/4** — [Q03](#article-619), [Q08](#article-449), [Q14](#article-525), [Q23](#article-622), [Q39](#article-400), [Q40](#article-601), [Q41](#article-601)

## What to investigate next

1. **Separate candidate misses from selection losses.** The reference reached the first 24 candidates for 49 questions. Of those, 26 kept it and 17 found sufficient alternatives. The six without a complete answer were Q08, Q16, Q26, Q41, Q49 and Q58. Inspect these six before widening the candidate pool. The run did not log a rejection reason for each candidate.
2. **Test headings at passage boundaries.** Q08 returned chunk 24163 ending at «ولا تمنن تستكثر». The explanation in 24164 was candidate 9. Q41 returned 26367 just before the discussion of retaliation in 26368. Q58 returned 24718 just before the distinction between hunting and meat in 24719. Recheck after changes to passage splitting.
3. **Keep difficult misses as regression cases.** Q40 retrieved the fire in Moses’ story instead of the grammatical question about «لعلكم تتقون». Q23 returned nothing. The intended passage was outside the first 24 in both cases. A lower threshold alone cannot recover those references from that pool.
4. **Check cross-article repetition.** Q52–Q54 returned parallel material in articles 477 and 498. It supplies useful evidence but does not represent independent corroboration. Evaluate diversity separately from answer coverage.

## Articles ranked by evidence quality

Each article has exactly three questions. Equal totals share a rank. Within a tie, the original draw order is preserved. Three questions are too few to infer overall article quality. The links open the question records below.

| Rank | IOQS | Sampled article | Points / 12 | Complete / 3 | Grades in question order |
| ---: | ---: | --- | ---: | ---: | --- |
| 1 | [461](#article-461) | مفهوم «ـوت» في القرآن | 12 | 3 | Q43 **4** · Q44 **4** · Q45 **4** |
| 2 | [580](#article-580) | هل يمكن أن يكون الزوج أو الولد عدوًّا رغم المحبة؟ | 11 | 3 | Q28 **4** · Q29 **3** · Q30 **4** |
| 2 | [471](#article-471) | ﴿أَوَلَمْ تُؤْمِن﴾ و﴿فَصُرْهُنَّ﴾: كيف تكشف تجربة إبراهيم معنى الإيمان وسرّ إحياء الموتى | 11 | 3 | Q31 **4** · Q32 **3** · Q33 **4** |
| 2 | [463](#article-463) | ﴿يَتَفَكَّرُونَ﴾ و﴿يَعْقِلُونَ﴾ في القرآن | 11 | 3 | Q46 **4** · Q47 **3** · Q48 **4** |
| 2 | [498](#article-498) | المثال الأول:﴿إِنْ هَٰذَانِ لَسَاحِرَانِ﴾: حين تكشف النجوى حدود القاعدة النحوية | 11 | 3 | Q52 **4** · Q53 **4** · Q54 **3** |
| 2 | [339](#article-339) | لماذا لا يذكر القرآن النكاح تقريبًا إلا مقرونًا بالمال، والإنفاق، والقدرة، والحقوق؟ | 11 | 3 | Q55 **4** · Q56 **4** · Q57 **3** |
| 7 | [591](#article-591) | الجزء الرابع: صيام الظهار وكفارة الأيمان — كيف يتحول الإخلال بالالتزام إلى عمل إصلاحي؟ | 10 | 3 | Q04 **4** · Q05 **4** · Q06 **2** |
| 7 | [379](#article-379) | ﴿الَّذِينَ لَمْ يَظْهَرُوا﴾ في آية الزينة: هل القيد عائد إلى ﴿الطِّفْلِ﴾ أم إلى ﴿التَّابِعِينَ﴾ ؟ | 10 | 3 | Q34 **3** · Q35 **3** · Q36 **4** |
| 9 | [370](#article-370) | الجزء العاشر (الفرج والفروج) | 9 | 2 | Q10 **4** · Q11 **4** · Q12 **1** |
| 9 | [364](#article-364) | الجزء  ( ٤ )  القنوت في القرآن | 9 | 2 | Q16 **1** · Q17 **4** · Q18 **4** |
| 9 | [560](#article-560) | الجزء الخامس :  من بدر إلى اليرموك: متى توقف العمل بالشهر الحرام المقوِّم؟ | 9 | 2 | Q25 **4** · Q26 **1** · Q27 **4** |
| 12 | [619](#article-619) | المقال السابع : من الأذان بالحج إلى إتمامه: كيف تُنظَّم منظومة الحج وتُحمى؟ | 8 | 2 | Q01 **4** · Q02 **4** · Q03 **0** |
| 12 | [474](#article-474) | ﴿ءَامَنَ﴾ ليس متعدّي ﴿أَمِنَ﴾ | 8 | 3 | Q19 **4** · Q20 **2** · Q21 **2** |
| 12 | [400](#article-400) | الاحتكام المرجعي في القرآن: دراسة تشغيلية لمفردات الحُجّة والمحاجّة والحِجّة والحج | 8 | 2 | Q37 **4** · Q38 **4** · Q39 **0** |
| 12 | [587](#article-587) | الجزء الثالث: ﴿فَفِدْيَةٌ مِنْ صِيَامٍ﴾ و﴿فَصِيَامُ ثَلَاثَةِ أَيَّامٍ فِي الْحَجِّ﴾ — لماذا يأتي الصيام فديةً للمريض في الحج بينما يُؤجَّل بسبب المرض في رمضان؟ | 8 | 2 | Q49 **1** · Q50 **3** · Q51 **4** |
| 12 | [485](#article-485) | صيد البحر وطعامه في القرآن | 8 | 2 | Q58 **1** · Q59 **4** · Q60 **3** |
| 17 | [622](#article-622) | المقال التاسع من سلسلة الحج — الجزء الثاني حماية شعائر الله وتعظيمها وتفعيل وظائفها | 7 | 2 | Q22 **3** · Q23 **0** · Q24 **4** |
| 18 | [449](#article-449) | سورة المدّثّر  من الاحتماء بالرسالة إلى القيام بالإنذار | 6 | 2 | Q07 **4** · Q08 **0** · Q09 **2** |
| 19 | [525](#article-525) | الجزء الخامس و الأخير : الميل والصلح والافتراق — متى تستمر العلاقة ومتى تنتهي؟ | 4 | 1 | Q13 **3** · Q14 **0** · Q15 **1** |
| 20 | [601](#article-601) | ملحق استقرائي أول: ﴿لَعَلَّكُمْ تَتَّقُونَ﴾ و﴿لَعَلَّهُمْ يَتَّقُونَ﴾  لماذا تأتي التقوى غايةً للتشريعات والتوجيهات القرآنية، وما علاقتها بالصيام؟ | 3 | 1 | Q40 **0** · Q41 **0** · Q42 **3** |

## Method and replay

- Start from active, complete article generations with matching article ownership, no deletion timestamp and vectors for model ID 2. The snapshot contained 267 eligible articles and 4,383 chunks. Sort by IOQS ID ascending. Shuffle once with Python 3.12 using `random.Random(20261225).shuffle(rows)`. Walk that list, skipping any ID adjacent to an already accepted ID. Stop at 20. This is a random sample subject to the spacing constraint. It was not balanced by theme or length.
- The 20 articles contained 332 indexed chunks. All stored ranges matched the full extracted texts (271,248 characters across the articles) with zero uncovered non-whitespace characters. The review used excerpts across each article and closer reading of the supporting passages. The coverage check was programmatic.
- Before retrieval, fix three Arabic questions, short keys and one supporting chunk per article. The questions include definitions, comparisons and applications. They are source-informed, sometimes using exact phrases. This is an answerable set, without unrelated controls. The earlier eight questions are excluded.
- Send each question alone through [search_candidates](../../src/retrieval/services/search.py) and apply [select_passages](../../src/retrieval/services/selection.py) to that same ordered list. This is the two-stage path used by search_articles. The run used 60 query embeddings, read-only PostgreSQL sessions and no recording, ingestion or corpus vector updates.
- Retrieval v1 used OpenAI text-embedding-3-large, model ID 2, 3,072 dimensions. Order by L2 distance then chunk ID, and select from 24 eligible candidates. Cosine similarity for unit vectors is 1 − distance²/2. The inclusive floor was 0.35. Keep up to six whole chunks, at most two per article, within 4,000 stored tokens. The [selection rules](progress.md#ranked-selection) also suppress overlap.
- Compare returned text to each key. A reference match establishes support because the passage was chosen for that answer. Inspect earlier and alternative passages for equivalent evidence. A title or shared phrase alone earns no credit. Count an unstated calculation as partial (Q26). The same assistant authored and judged the questions. There was no independent assessor. This is a baseline for paired comparisons, not an estimate for all user traffic.
- For a repeat run, keep the CSV questions and keys fixed. Send only `question_ar`, in ID order. Record settings, corpus revision and returned passages. Rejudge against the keys after reindexing because chunk and generation IDs can change. Compare per-question gains and losses alongside the totals. The sample is too small to justify changing production limits on its own.

The [CSV](retrieval_60.csv) includes the 24 candidate IDs in order, all selected IDs, article and generation IDs, cosine scores rounded to six decimals, token totals, evidence positions and links. Parallel list fields use spaces and preserve order. Ranks start at one. Blank ranks mean absent. The original reference list can be checked by hashing one UTF-8 line per row with the three values `reference_chunk|question_ar|answer_key_ar`, ending each line with LF. SHA-256 was `4c7c7acede03815680e681e343024274e5ff3f80bce205397e0f1c5542597ea4`.

## Question records

Articles appear in draw order. Each reference link opens the original supporting passage. Evidence links show the result position followed by the returned chunk ID. For grade 1 they point to partial evidence. A plus joins two passages. A dash means no supporting passage. All links use the development hostname and may expire after a rebuild.

### Article 619

[المقال السابع : من الأذان بالحج إلى إتمامه: كيف تُنظَّم منظومة الحج وتُحمى؟](https://diagnostics.rag-ai.org/articles/619) · Generation 1325 · 21 chunks · **8/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q01 | كيف يطبّق الباحث مبدأ إتيان البيوت من أبوابها على عمله العلمي؟ | يختبر ويمحّص ويقيم البينات بدل فرض النتائج بالنفوذ. | [26853](https://diagnostics.rag-ai.org/articles/619/generations/1325/chunks/26853) | [1 · 26853](https://diagnostics.rag-ai.org/articles/619/generations/1325/chunks/26853) | **4** |
| Q02 | لماذا توصف الفتنة بأنها أشد من القتل في سياق حماية الحج؟ | القتل يقطع المسار والفتنة تكره صاحبه على تحريفه من الداخل. | [26859](https://diagnostics.rag-ai.org/articles/619/generations/1325/chunks/26859) | [1 · 26859](https://diagnostics.rag-ai.org/articles/619/generations/1325/chunks/26859) | **4** |
| Q03 | كيف يمكن لجماعة تملك موارد كافية أن تلقي بنفسها إلى التهلكة؟ | تحجب الموارد وقت الحاجة أو تستنزفها لمكاسب عاجلة. | [26865](https://diagnostics.rag-ai.org/articles/619/generations/1325/chunks/26865) | — | **0** |

- Q03 — تتناول النتائج فساد المترفين، وتغيب آلية حجب الموارد أو استنزافها.

### Article 591

[الجزء الرابع: صيام الظهار وكفارة الأيمان — كيف يتحول الإخلال بالالتزام إلى عمل إصلاحي؟](https://diagnostics.rag-ai.org/articles/591) · Generation 1298 · 19 chunks · **10/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q04 | ما الذي يحققه تتابع الشهرين قبل التماس في صيام الظهار؟ | يمنع تفريق الإصلاح ويشترط استكمال الانضباط قبل استئناف العلاقة. | [26195](https://diagnostics.rag-ai.org/articles/591/generations/1298/chunks/26195) | [1 · 26194](https://diagnostics.rag-ai.org/articles/591/generations/1298/chunks/26194) | **4** |
| Q05 | هل اعتراض الزوجة وحده يكفي للانتقال من صيام الظهار إلى الإطعام؟ | لا، تراعى الحقوق والظروف الأسرية دون اعتبار الاعتراض وحده كافيا. | [26198](https://diagnostics.rag-ai.org/articles/591/generations/1298/chunks/26198) | [1 · 26198](https://diagnostics.rag-ai.org/articles/591/generations/1298/chunks/26198) | **4** |
| Q06 | هل يسبق الصيام الإطعام في كفارة اليمين كما في الظهار؟ | يتقدم عليه في الظهار ويتأخر عنه وعن الكسوة والتحرير في اليمين. | [26205](https://diagnostics.rag-ai.org/articles/591/generations/1298/chunks/26205) | [3 · 26196](https://diagnostics.rag-ai.org/articles/591/generations/1298/chunks/26196) + [4 · 26351](https://diagnostics.rag-ai.org/articles/600/generations/1306/chunks/26351) | **2** |

- Q04 — المقطع المجاور يورد دلالة التتابع وشرط العودة معا.
- Q06 — يوضح الثالث ترتيب الظهار والرابع ترتيب اليمين.

### Article 449

[سورة المدّثّر  من الاحتماء بالرسالة إلى القيام بالإنذار](https://diagnostics.rag-ai.org/articles/449) · Generation 1170 · 15 chunks · **6/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q07 | ما الفرق بين قيام المزمل وقيام المدثر من حيث مهمة الرسول؟ | الأول إعداد داخلي للقول والثاني إنذار علني. | [24174](https://diagnostics.rag-ai.org/articles/449/generations/1170/chunks/24174) | [1 · 24174](https://diagnostics.rag-ai.org/articles/449/generations/1170/chunks/24174) | **4** |
| Q08 | ما المكسب الذي يحذر منه قوله «ولا تمنن تستكثر» في عمل الداعية؟ | تحويل العطاء إلى تبعية أو نفوذ أو مقابل شخصي. | [24164](https://diagnostics.rag-ai.org/articles/449/generations/1170/chunks/24164) | — | **0** |
| Q09 | كيف يفسر «كنا نخوض مع الخائضين» ضمن أسباب دخول سقر؟ | اتباع التيار بلا معيار وفقدان استقلال الموقف. | [24170](https://diagnostics.rag-ai.org/articles/449/generations/1170/chunks/24170) | [4 · 23925](https://diagnostics.rag-ai.org/articles/429/generations/1150/chunks/23925) | **2** |

- Q08 — ينتهي الأول بعنوان «ولا تمنن تستكثر» قبل شرح المقابل الشخصي.
- Q09 — يشرح الرابع من مقال آخر استبدال المعيار بحركة الجماعة.

### Article 370

[الجزء العاشر (الفرج والفروج)](https://diagnostics.rag-ai.org/articles/370) · Generation 1094 · 6 chunks · **9/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q10 | ما المقصود بالفروج حين يصف القرآن بنية السماء؟ | شقوق أو ثغرات ينفيها إحكام البناء. | [23158](https://diagnostics.rag-ai.org/articles/370/generations/1094/chunks/23158) | [1 · 23157](https://diagnostics.rag-ai.org/articles/370/generations/1094/chunks/23157) | **4** |
| Q11 | كيف يرتبط إحصان الفرج بسلامة النسب والبيت؟ | يحمي منفذ العلاقة الخاصة من نفاذ غير مشروع. | [23159](https://diagnostics.rag-ai.org/articles/370/generations/1094/chunks/23159) | [1 · 23159](https://diagnostics.rag-ai.org/articles/370/generations/1094/chunks/23159) | **4** |
| Q12 | ماذا يضبط كل من الصدقة والصوم وحفظ الفرج في آية الأحزاب؟ | المورد ثم الرغبة ثم منفذ تحول الرغبة إلى خرق اجتماعي. | [23162](https://diagnostics.rag-ai.org/articles/370/generations/1094/chunks/23162) | [2 · 23155](https://diagnostics.rag-ai.org/articles/369/generations/1093/chunks/23155) + [3 · 23153](https://diagnostics.rag-ai.org/articles/369/generations/1093/chunks/23153) | **1** |

- Q10 — تفسير شقوق السماء ظاهر في آخر المقطع السابق.
- Q12 — يتضح ضبط المورد والرغبة دون شرح وظيفة حفظ الفرج.

### Article 525

[الجزء الخامس و الأخير : الميل والصلح والافتراق — متى تستمر العلاقة ومتى تنتهي؟](https://diagnostics.rag-ai.org/articles/525) · Generation 1240 · 8 chunks · **4/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q13 | هل العدل في الآيتين ٣ و١٢٩ من النساء يعالج المسألة نفسها؟ | الأول لتنظيم حماية اليتامى والثاني للميل داخل العلاقات القائمة. | [25339](https://diagnostics.rag-ai.org/articles/525/generations/1240/chunks/25339) | [3 · 25338](https://diagnostics.rag-ai.org/articles/525/generations/1240/chunks/25338) | **3** |
| Q14 | متى تصبح المرأة كالمعلقة رغم بقاء عقدها؟ | لا تنال حقوقها ولا تنتهي العلاقة لتعيد تنظيم شؤونها. | [25340](https://diagnostics.rag-ai.org/articles/525/generations/1240/chunks/25340) | — | **0** |
| Q15 | إذا افترق الزوجان فهل تنتقل أموال يتامى المرأة إلى البعل؟ | لا، تبقى حقوق اليتامى والالتزامات السابقة محفوظة. | [25341](https://diagnostics.rag-ai.org/articles/525/generations/1240/chunks/25341) | [4 · 25331](https://diagnostics.rag-ai.org/articles/524/generations/1239/chunks/25331) | **1** |

- Q13 — ترد المقارنة كاملة في نهاية المقطع السابق.
- Q14 — تربص الغائب وأحكام الطلاق لا تشرح تعليق المرأة بالميل.
- Q15 — يثبت بقاء الملكية عند العقد دون بحث الافتراق.

### Article 364

[الجزء  ( ٤ )  القنوت في القرآن](https://diagnostics.rag-ai.org/articles/364) · Generation 1088 · 4 chunks · **9/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q16 | هل القنوت في «كل له قانتون» اختيار أخلاقي للمخلوقات؟ | هو خضوع كوني لقوانين الله لا اختيار أخلاقي. | [23113](https://diagnostics.rag-ai.org/articles/364/generations/1088/chunks/23113) | [2 · 23114](https://diagnostics.rag-ai.org/articles/364/generations/1088/chunks/23114) | **1** |
| Q17 | لماذا لا تكفي طاعة أمر واحد لوصف الإنسان بالقنوت؟ | القنوت دوام الامتثال حتى يصير حالة مستقرة. | [23115](https://diagnostics.rag-ai.org/articles/364/generations/1088/chunks/23115) | [1 · 23115](https://diagnostics.rag-ai.org/articles/364/generations/1088/chunks/23115) | **4** |
| Q18 | ما دلالة مجيء القانتين بعد المؤمنين في سورة الأحزاب؟ | الإيمان يحسم المرجعية والقنوت يحولها إلى انضباط مستمر. | [23116](https://diagnostics.rag-ai.org/articles/364/generations/1088/chunks/23116) | [1 · 23115](https://diagnostics.rag-ai.org/articles/364/generations/1088/chunks/23115) | **4** |

- Q16 — تعريف عام للانضباط دون التمييز بين الخضوع الكوني والاختيار.
- Q18 — آخر المقطع السابق يفسر الانتقال من المرجعية إلى الانضباط.

### Article 474

[﴿ءَامَنَ﴾ ليس متعدّي ﴿أَمِنَ﴾](https://diagnostics.rag-ai.org/articles/474) · Generation 1194 · 25 chunks · **8/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q19 | ما الفرق بين «آمنكم عليه» و«أمنتكم» في كلام يعقوب لبنيه؟ | الثانية ثقة سابقة والأولى سؤال عن حجية تعهداتهم الجديدة. | [24583](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24583) | [1 · 24583](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24583) | **4** |
| Q20 | ما أثر اختلاف حرف الجر في «يؤمن بالله ويؤمن للمؤمنين»؟ | الباء لمتعلق الحجية واللام لما يأتي من جهة الشخص. | [24588](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24588) | [5 · 24587](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24587) | **2** |
| Q21 | كيف أمكن للأعراب أن يقولوا أسلمنا قبل دخول الإيمان في قلوبهم؟ | الإسلام دخول عملي في النظام والإيمان حجية داخلية مؤثرة. | [24590](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24590) | [1 · 24589](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24589) + [2 · 24591](https://diagnostics.rag-ai.org/articles/474/generations/1194/chunks/24591) | **2** |

- Q20 — ينتهي الخامس بالفرق بين الباء واللام.
- Q21 — الأول يثبت عدم الترادف والثاني يشرح الدخول العملي والحالة الداخلية.

### Article 622

[المقال التاسع من سلسلة الحج — الجزء الثاني حماية شعائر الله وتعظيمها وتفعيل وظائفها](https://diagnostics.rag-ai.org/articles/622) · Generation 1328 · 50 chunks · **7/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q22 | هل يكفي منع الاعتداء على الشعيرة لتعظيمها؟ وما الفرق عن تعظيم الحرمات؟ | الحرمات تصان حدودها والشعائر تحتاج أيضا إلى تفعيل وظائفها. | [26943](https://diagnostics.rag-ai.org/articles/622/generations/1328/chunks/26943) | [2 · 26943](https://diagnostics.rag-ai.org/articles/622/generations/1328/chunks/26943) | **3** |
| Q23 | لماذا لا تقاس قيمة شعيرة البدن بكمية اللحوم والدماء؟ | المعيار التقوى وتحقيق المقاصد لا مقدار المادة المستهلكة. | [26959](https://diagnostics.rag-ai.org/articles/622/generations/1328/chunks/26959) | — | **0** |
| Q24 | ما وظيفة القلائد مقارنة بالهدي في منظومة الحج؟ | القلائد تحفظ الحقوق والضمانات والهدي يوجه الموارد إلى محالها. | [26968](https://diagnostics.rag-ai.org/articles/622/generations/1328/chunks/26968) | [1 · 26991](https://diagnostics.rag-ai.org/articles/623/generations/1329/chunks/26991) | **4** |

- Q23 — لم يتجاوز أي مقطع عتبة الاختيار، ولم يظهر المرجع بين المرشحين.
- Q24 — يقابل مقال آخر بين الموارد الموجهة وضمان نفاذ الالتزامات.

### Article 560

[الجزء الخامس :  من بدر إلى اليرموك: متى توقف العمل بالشهر الحرام المقوِّم؟](https://diagnostics.rag-ai.org/articles/560) · Generation 1274 · 13 chunks · **9/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q25 | أي تاريخ موسمي يقترحه البحث لغزوة بدر بدلا من ١٣ مارس؟ | أواخر سبتمبر أو أوائل أكتوبر. | [25784](https://diagnostics.rag-ai.org/articles/560/generations/1274/chunks/25784) | [1 · 25784](https://diagnostics.rag-ai.org/articles/560/generations/1274/chunks/25784) | **4** |
| Q26 | كم يوما يُتوقع أن تنزاح الشهور عن الفصول خلال ١٣ سنة بلا تصحيح؟ | نحو ١٤١٫٤٤ يوما بمعدل ١٠٫٨٨ سنويا. | [25788](https://diagnostics.rag-ai.org/articles/560/generations/1274/chunks/25788) | [3 · 25735](https://diagnostics.rag-ai.org/articles/557/generations/1271/chunks/25735) | **1** |
| Q27 | هل حُسم تاريخ توقف العمل بالشهر المقوّم في العصر الأموي؟ | طُرح احتمال ارتباطه بالاضطرابات السياسية دون جزم. | [25790](https://diagnostics.rag-ai.org/articles/560/generations/1274/chunks/25790) | [1 · 25790](https://diagnostics.rag-ai.org/articles/560/generations/1274/chunks/25790) | **4** |

- Q26 — يعطي المعدل السنوي فقط. يلزم حساب الفرق لثلاث عشرة سنة.

### Article 580

[هل يمكن أن يكون الزوج أو الولد عدوًّا رغم المحبة؟](https://diagnostics.rag-ai.org/articles/580) · Generation 1290 · 13 chunks · **11/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q28 | كيف يكون الابن بارا بوالديه ومع ذلك يصدر عنه أثر العداوة؟ | قد يدفع الحرص على مستقبله إلى تصرف غير مشروع دون عداوة دائمة. | [26069](https://diagnostics.rag-ai.org/articles/580/generations/1290/chunks/26069) | [1 · 26069](https://diagnostics.rag-ai.org/articles/580/generations/1290/chunks/26069) | **4** |
| Q29 | كيف يختلف الصفح عن العفو والمغفرة عند وقوع إساءة أسرية؟ | العفو ترك المؤاخذة والصفح تجاوزها والمغفرة سترها ومعالجة تبعاتها. | [26072](https://diagnostics.rag-ai.org/articles/580/generations/1290/chunks/26072) | [2 · 26071](https://diagnostics.rag-ai.org/articles/580/generations/1290/chunks/26071) | **3** |
| Q30 | ما الفرق بين عداوة بعض الأولاد وكون الأموال والأولاد فتنة؟ | العداوة أثر ضار والفتنة اختبار يكشف الاختيارات. | [26074](https://diagnostics.rag-ai.org/articles/580/generations/1290/chunks/26074) | [1 · 26073](https://diagnostics.rag-ai.org/articles/580/generations/1290/chunks/26073) | **4** |

- Q29 — التعريفات الثلاثة في نهاية المقطع السابق.
- Q30 — يفرق مباشرة بين الضرر والاختبار.

### Article 471

[﴿أَوَلَمْ تُؤْمِن﴾ و﴿فَصُرْهُنَّ﴾: كيف تكشف تجربة إبراهيم معنى الإيمان وسرّ إحياء الموتى](https://diagnostics.rag-ai.org/articles/471) · Generation 1191 · 31 chunks · **11/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q31 | هل كان طلب إبراهيم رؤية إحياء الموتى شكا في قدرة ربه؟ | حسم من يحيي وسأل عن الكيفية، ويؤكد ذلك جوابه بلى. | [24507](https://diagnostics.rag-ai.org/articles/471/generations/1191/chunks/24507) | [1 · 24525](https://diagnostics.rag-ai.org/articles/471/generations/1191/chunks/24525) | **4** |
| Q32 | أين وقع الموت في تجربة طيور إبراهيم وهل حُددت أداة التنفيذ؟ | يفهمه الكاتب من فصرهن ويترك الكيفية مفتوحة. | [24515](https://diagnostics.rag-ai.org/articles/471/generations/1191/chunks/24515) | [2 · 24516](https://diagnostics.rag-ai.org/articles/471/generations/1191/chunks/24516) | **3** |
| Q33 | ما الذي يضيفه توزيع أجزاء الطيور على جبال منفصلة لتجربة الإحياء؟ | يختبر استعادة هوية الذات بعد تفرق أجزائها مكانيا. | [24518](https://diagnostics.rag-ai.org/articles/471/generations/1191/chunks/24518) | [1 · 24518](https://diagnostics.rag-ai.org/articles/471/generations/1191/chunks/24518) | **4** |

- Q31 — خاتمة المقال تفسر «كيف» و«بلى» وغاية الرؤية.
- Q32 — بداية المقطع التالي تحدد موضع الموت وتترك الأداة مفتوحة.

### Article 379

[﴿الَّذِينَ لَمْ يَظْهَرُوا﴾ في آية الزينة: هل القيد عائد إلى ﴿الطِّفْلِ﴾ أم إلى ﴿التَّابِعِينَ﴾ ؟](https://diagnostics.rag-ai.org/articles/379) · Generation 1102 · 13 chunks · **10/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q34 | على من يعود ضمير الجمع في «الذين لم يظهروا على عورات النساء»؟ | على التابعين بنوعيهم، غير أولي الإربة والطفل. | [23213](https://diagnostics.rag-ai.org/articles/379/generations/1102/chunks/23213) | [3 · 24127](https://diagnostics.rag-ai.org/articles/446/generations/1167/chunks/24127) | **3** |
| Q35 | هل الظهور على عورات النساء مجرد رؤية بصرية؟ | هو قدرة إدراكية تربط المشهد بالشهوة أو التتبع. | [23208](https://diagnostics.rag-ai.org/articles/379/generations/1102/chunks/23208) | [2 · 23208](https://diagnostics.rag-ai.org/articles/379/generations/1102/chunks/23208) | **3** |
| Q36 | لماذا أفرد لفظ الطفل في آية الزينة وجمع في آية الاستئذان؟ | الأول حالة إدراكية ضمن التابعين والثاني جماعة تنتقل إلى حكم جديد. | [23216](https://diagnostics.rag-ai.org/articles/379/generations/1102/chunks/23216) | [1 · 23205](https://diagnostics.rag-ai.org/articles/379/generations/1102/chunks/23205) | **4** |

- Q34 — يصرح الثالث بأن التابعين عنوان جامع للفئتين.
- Q36 — مقدمة المقال تعرض المقارنة صراحة.

### Article 400

[الاحتكام المرجعي في القرآن: دراسة تشغيلية لمفردات الحُجّة والمحاجّة والحِجّة والحج](https://diagnostics.rag-ai.org/articles/400) · Generation 1122 · 13 chunks · **8/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q37 | ما الفرق بين الجدال والمحاجة في طريقة حسم النزاع؟ | الجدال يقابل الأقوال والمحاجة ترفعها إلى مرجعية تفصل. | [23461](https://diagnostics.rag-ai.org/articles/400/generations/1122/chunks/23461) | [1 · 23462](https://diagnostics.rag-ai.org/articles/400/generations/1122/chunks/23462) | **4** |
| Q38 | لماذا قيل «ثماني حجج» في عقد موسى بدلا من ثماني سنين؟ | كل حجة دورة التزام يحاسب فيها على الوفاء بالعقد. | [23469](https://diagnostics.rag-ai.org/articles/400/generations/1122/chunks/23469) | [1 · 26655](https://diagnostics.rag-ai.org/articles/611/generations/1317/chunks/26655) | **4** |
| Q39 | كيف يقطع إرسال الرسل حجة الناس على الله يوم الحساب؟ | يمنع الاحتجاج بغياب البيان بعد وصوله. | [23467](https://diagnostics.rag-ai.org/articles/400/generations/1122/chunks/23467) | — | **0** |

- Q37 — خلاصة المقطع التالي تميز تبادل الأقوال عن الاحتكام.
- Q38 — شرح الدورة العقدية مكرر في مقال آخر.
- Q39 — ترد مهمة البلاغ وقيام الحجة دون بيان سقوط عذر الناس يوم الحساب.

### Article 601

[ملحق استقرائي أول: ﴿لَعَلَّكُمْ تَتَّقُونَ﴾ و﴿لَعَلَّهُمْ يَتَّقُونَ﴾  لماذا تأتي التقوى غايةً للتشريعات والتوجيهات القرآنية، وما علاقتها بالصيام؟](https://diagnostics.rag-ai.org/articles/601) · Generation 1307 · 28 chunks · **3/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q40 | هل يصح تقدير كلمة «النار» بعد كل موضع ورد فيه «لعلكم تتقون»؟ | لا، يحدد السياق الخطر المراد الوقاية منه. | [26362](https://diagnostics.rag-ai.org/articles/601/generations/1307/chunks/26362) | — | **0** |
| Q41 | ما علاقة التقوى بالقصاص ومنع الثأر المتبادل؟ | نظام عادل يحمي الحياة ويقطع تكرار الانتقام. | [26368](https://diagnostics.rag-ai.org/articles/601/generations/1307/chunks/26368) | — | **0** |
| Q42 | لماذا يعم بيان حدود الصيام الناس مع أن التكليف موجه لجماعة محددة؟ | الانتفاع الوقائي بالبيان أعم من المشاركة في البرنامج. | [26384](https://diagnostics.rag-ai.org/articles/601/generations/1307/chunks/26384) | [2 · 26618](https://diagnostics.rag-ai.org/articles/609/generations/1315/chunks/26618) | **3** |

- Q40 — طغت قصة نار موسى وغاب تحليل متعلق التقوى.
- Q41 — ينتهي الأول بعنوان الوقاية من الاعتداء على الحياة دون آلية منع الثأر.
- Q42 — يوضح الثاني اختلاف جهة التكليف عن جمهور البيان.

### Article 461

[مفهوم «ـوت» في القرآن](https://diagnostics.rag-ai.org/articles/461) · Generation 1181 · 11 chunks · **12/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q43 | كيف تقابل دلالة اسم طالوت دلالة اسم جالوت؟ | بسطة القدرة المنضبطة مقابل القوة الجائلة في المجال. | [24323](https://diagnostics.rag-ai.org/articles/461/generations/1181/chunks/24323) | [1 · 24317](https://diagnostics.rag-ai.org/articles/461/generations/1181/chunks/24317) | **4** |
| Q44 | ما الفرق الدلالي المقترح بين هاروت وماروت من جهة البنية والحركة؟ | هاروت اختلال التماسك وماروت اضطراب الحركة. | [24320](https://diagnostics.rag-ai.org/articles/461/generations/1181/chunks/24320) | [1 · 24256](https://diagnostics.rag-ai.org/articles/455/generations/1175/chunks/24256) | **4** |
| Q45 | لماذا لا يساوي الطاغوت مجرد شخص طغى؟ | الطاغوت صار مرجعية وولاية وجهة تحاكم. | [24321](https://diagnostics.rag-ai.org/articles/461/generations/1181/chunks/24321) | [1 · 24321](https://diagnostics.rag-ai.org/articles/461/generations/1181/chunks/24321) | **4** |

- Q43 — يشرح امتداد قدرة طالوت وحركة جالوت في المجال.
- Q44 — يقابل بين اختلال التماسك واضطراب الحركة في مصدر آخر.

### Article 463

[﴿يَتَفَكَّرُونَ﴾ و﴿يَعْقِلُونَ﴾ في القرآن](https://diagnostics.rag-ai.org/articles/463) · Generation 1183 · 25 chunks · **11/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q46 | لماذا ختم اختلاف الثمار التي تسقى بماء واحد في سورة الرعد بيعقلون؟ | يلزم ربط وحدة الماء باختلاف الناتج دون اختزاله في عامل واحد. | [24348](https://diagnostics.rag-ai.org/articles/463/generations/1183/chunks/24348) | [1 · 26229](https://diagnostics.rag-ai.org/articles/592/generations/1299/chunks/26229) | **4** |
| Q47 | ما صلة مناداة النبي من وراء الحجرات بعدم التعقل؟ | لم يربطوا أسلوب الخطاب بالمقام والخصوصية. | [24361](https://diagnostics.rag-ai.org/articles/463/generations/1183/chunks/24361) | [2 · 26225](https://diagnostics.rag-ai.org/articles/592/generations/1299/chunks/26225) | **3** |
| Q48 | كيف يعرف الإنسان أن الله أنزل الماء ثم يوصف بأنه لا يعقل؟ | يعرف المعلومة ويفصلها عن مقتضاها في موقفه. | [24359](https://diagnostics.rag-ai.org/articles/463/generations/1183/chunks/24359) | [1 · 26213](https://diagnostics.rag-ai.org/articles/592/generations/1299/chunks/26213) | **4** |

- Q46 — يعرض مثال الماء الواحد ويرفض رد النتيجة إلى عامل منفرد.
- Q47 — يربط أسلوب النداء بمقام الشخص وخصوصيته.
- Q48 — يشرح الفرق بين صحة الجواب وانعكاسه على الموقف.

### Article 587

[الجزء الثالث: ﴿فَفِدْيَةٌ مِنْ صِيَامٍ﴾ و﴿فَصِيَامُ ثَلَاثَةِ أَيَّامٍ فِي الْحَجِّ﴾ — لماذا يأتي الصيام فديةً للمريض في الحج بينما يُؤجَّل بسبب المرض في رمضان؟](https://diagnostics.rag-ai.org/articles/587) · Generation 1295 · 19 chunks · **8/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q49 | لماذا يكون الصيام فدية للمريض في الحج ويؤجل للمريض في رمضان؟ | يعالج اختلال القدرة في الحج والمرض يمنع أداء برنامج رمضان في وقته. | [26130](https://diagnostics.rag-ai.org/articles/587/generations/1295/chunks/26130) | [1 · 26128](https://diagnostics.rag-ai.org/articles/587/generations/1295/chunks/26128) | **1** |
| Q50 | كيف يعوض الحاج بعمله ما عجز عن تقديمه من الهدي؟ | يقدم زمنا وجهدا نافعين بدل المساهمة المادية. | [26132](https://diagnostics.rag-ai.org/articles/587/generations/1295/chunks/26132) | [2 · 26921](https://diagnostics.rag-ai.org/articles/621/generations/1327/chunks/26921) | **3** |
| Q51 | لماذا يمتد صيام الحج سبعة أيام بعد الرجوع؟ | تستمر المسؤولية بمساهمة نافعة في المجتمع بعد العودة. | [26134](https://diagnostics.rag-ai.org/articles/587/generations/1295/chunks/26134) | [1 · 26134](https://diagnostics.rag-ai.org/articles/587/generations/1295/chunks/26134) | **4** |

- Q49 — يعرض الفدية والآيتين دون تفسير وظيفة التأجيل في رمضان.
- Q50 — يفسر الصيام بالمساهمة بالوقت والجهد عند تعذر الهدي.

### Article 498

[المثال الأول:﴿إِنْ هَٰذَانِ لَسَاحِرَانِ﴾: حين تكشف النجوى حدود القاعدة النحوية](https://diagnostics.rag-ai.org/articles/498) · Generation 1215 · 6 chunks · **11/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q52 | كيف نعرف أن المتناجين كانوا يتحدثون عن موسى وهارون لا إليهما؟ | استعملوا ضمير الغائب ثم استعملوا يا موسى عند المواجهة. | [24915](https://diagnostics.rag-ai.org/articles/498/generations/1215/chunks/24915) | [1 · 24632](https://diagnostics.rag-ai.org/articles/477/generations/1197/chunks/24632) | **4** |
| Q53 | ماذا تضيف «هذان» إلى المعنى لو قورنت بقولنا إنهما ساحران؟ | إبراز المشار إليهما أولا ثم تثبيت حكم السحر عليهما. | [24916](https://diagnostics.rag-ai.org/articles/498/generations/1215/chunks/24916) | [1 · 24632](https://diagnostics.rag-ai.org/articles/477/generations/1197/chunks/24632) | **4** |
| Q54 | لماذا يثير بقاء هذان بعد إن إشكالا وفق قاعدة نصب المثنى؟ | المتوقع هذين بالياء والقراءة تبرز استقلال وظيفة الإشارة. | [24917](https://diagnostics.rag-ai.org/articles/498/generations/1215/chunks/24917) | [3 · 24634](https://diagnostics.rag-ai.org/articles/477/generations/1197/chunks/24634) | **3** |

- Q52 — ترد المقارنة مع النداء المباشر في مقال مواز.
- Q53 — يعرض الأول مرحلتي الإشارة ثم الحكم.
- Q54 — الأول يبين الإعراب المتوقع والثالث يشرح أيضا استقلال الإشارة.

### Article 339

[لماذا لا يذكر القرآن النكاح تقريبًا إلا مقرونًا بالمال، والإنفاق، والقدرة، والحقوق؟](https://diagnostics.rag-ai.org/articles/339) · Generation 1079 · 3 chunks · **11/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q55 | ما معنى الطول في سياق القدرة على النكاح؟ | القدرة المالية على الإعالة. | [22903](https://diagnostics.rag-ai.org/articles/339/generations/1079/chunks/22903) | [1 · 22902](https://diagnostics.rag-ai.org/articles/339/generations/1079/chunks/22902) | **4** |
| Q56 | ما الدور الاقتصادي للصداق عند دخول عقد النكاح؟ | إعلان تحمل المسؤولية وإثبات القدرة المالية. | [22903](https://diagnostics.rag-ai.org/articles/339/generations/1079/chunks/22903) | [1 · 22903](https://diagnostics.rag-ai.org/articles/339/generations/1079/chunks/22903) | **4** |
| Q57 | كيف يمكن للزواج أن يعالج الفقر رغم ما يرتبه من نفقات؟ | ينظم الإنتاج ويوزع الأعباء ويدفع إلى العمل. | [22904](https://diagnostics.rag-ai.org/articles/339/generations/1079/chunks/22904) | [2 · 22904](https://diagnostics.rag-ai.org/articles/339/generations/1079/chunks/22904) | **3** |

- Q55 — نهاية المقطع السابق تعرف الطول بالقدرة المالية.

### Article 485

[صيد البحر وطعامه في القرآن](https://diagnostics.rag-ai.org/articles/485) · Generation 1203 · 9 chunks · **8/12**

| ID | السؤال | الجواب المرجعي بحسب المقال | Reference | Evidence | Grade |
| --- | --- | --- | ---: | --- | ---: |
| Q58 | هل تحريم صيد البر أثناء الإحرام يعني تحريم لحوم الحيوان البري بذاتها؟ | المستهدف فعل الصيد والقتل لتخفيف الضغط على الحيوانات. | [24719](https://diagnostics.rag-ai.org/articles/485/generations/1203/chunks/24719) | [1 · 24718](https://diagnostics.rag-ai.org/articles/485/generations/1203/chunks/24718) + [2 · 25728](https://diagnostics.rag-ai.org/articles/556/generations/1270/chunks/25728) | **1** |
| Q59 | إذا عاد الضمير في طعامه إلى البحر فما الذي يميز طعام البحر عن صيده؟ | قد يوفر البحر غذاء يحصل عليه دون عملية صيد. | [24721](https://diagnostics.rag-ai.org/articles/485/generations/1203/chunks/24721) | [1 · 24721](https://diagnostics.rag-ai.org/articles/485/generations/1203/chunks/24721) | **4** |
| Q60 | لماذا ذكرت السيارة في «متاعا لكم وللسيارة» عند إباحة صيد البحر؟ | للمسافر حاجة إلى مورد متاح أثناء الحركة مع توقف صيد البر. | [24723](https://diagnostics.rag-ai.org/articles/485/generations/1203/chunks/24723) | [2 · 24723](https://diagnostics.rag-ai.org/articles/485/generations/1203/chunks/24723) | **3** |

- Q58 — ترد الحرمة الزمنية والنهي عن القتل دون الفصل الصريح بين الصيد واللحم.
