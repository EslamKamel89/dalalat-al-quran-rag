# B24 validation on new articles and unrelated questions

> **Subsequent decision** — [B24](../../commands.md#retrieval-settings) is now the default. The original baseline used 24 candidates, 6 passages, 2 per article, 4,000 tokens and minimum similarity 0.35. All results retain their original labels.

25 December 2026 · [Original experiment](retrieval_60_ab.md) · [All 80 paired results](retrieval_b24_validation.csv)

**B24 found complete evidence for 52 of 60 new article questions (86.7%). Current found 48 (80.0%).** Both returned nothing for all 20 unrelated controls. B24 gained four answers and lost none, at the cost of 72.1% more stored context. The first passage was identical for every query. The benefit is broader coverage for readers or tools that use multiple passages.

## Recommendation before adoption

Keep the defaults unchanged. The improvement repeated on a second sample, but the earlier 90% result did not repeat exactly. B24 makes the strongest case when full evidence coverage matters more than context size. For readers who inspect only the first two results the profiles tied. A useful next comparison would change only the per-article limit to three, keeping 4,000 tokens, to measure how much of the gain survives with a smaller budget. This variant was not run here.

## Paired results

| Measure | Current | B24 |
| --- | ---: | ---: |
| Candidates / maximum returned / per article | 24 / 6 / 2 | 24 / 8 / 3 |
| Token budget / minimum similarity | 4,000 / 0.35 | 6,800 / 0.35 |
| Complete evidence in first passage | 34/60 | 34/60 |
| Complete by second | 46/60 | 46/60 |
| Complete by third | 46/60 | 48/60 |
| Complete by fourth | 48/60 | 50/60 |
| Complete by sixth | 48/60 | 51/60 |
| Complete anywhere | 48/60 | 52/60 |
| Partial evidence | 5 | 3 |
| No supporting evidence | 7 | 5 |
| Empty result on answerable question | 1 | 1 |
| Expected article returned | 50 | 52 |
| Exact reference in candidate pool | 46 | 46 |
| Exact reference returned | 23 | 36 |
| Weighted grade / 10 | 7.54 | 7.88 |
| Passages returned | 239 | 410 |
| Average passages | 3.98 | 6.83 |
| Total stored tokens | 202,631 | 348,747 |
| Mean stored tokens per article question | 3,377 | 5,812 |
| Unrelated questions with any result | 0/20 | 0/20 |

The 20 controls are scored separately. Empty answers to unrelated questions do not increase the 60-question coverage score. Token counts use stored passage costs including titles and sections, not metered query or ChatGPT tokens. The extra 171 passages yielded four additional supported questions. Retrieving 13 more exact references translated into only three new complete answers from those references. Several neighboring passages already contained the needed explanation.

## The four gains

| ID | Current to B24 | Evidence review |
| --- | --- | --- |
| H22 | Miss to rank 6 | Chunk 25427 explicitly contrasts denial with the text confirming the utterance. It needed 810 tokens with only 470 left under Current. |
| H42 | Partial to rank 3 | Chunk 26006 completes the argument about Gog and Magog. Current had already used both slots for this article. |
| H44 | Partial to rank 3 | Chunk 24139 makes the missing contrast explicit. It was also the third passage from its article. |
| H56 | Miss to rank 8 | Chunk 25170 identifies both parties assessing the situation. It needed 751 tokens with 678 left under Current. B24 also had room for eight results. |

The two third-place gains show a direct constraint in Current. Token comparisons use the space remaining when each candidate was reached. Changing several limits together does not isolate their individual effects. These are four paired gains on four articles, a small sample for a permanent decision.

## Remaining failure cases

Six of the eight incomplete questions have no exact reference in the first 24 candidates. H12 and H14 are the exceptions. The candidate rank refers to the preselected reference. Other passages can still provide support.

| ID | B24 | Reference candidate | What is missing |
| --- | --- | ---: | --- |
| H03 | Partial | — | General distinction between answering and responding, without the medical example. |
| H04 | Miss | — | No passage connects the grant of land to the need to enter it. |
| H05 | Partial | — | The threads and dawn are discussed without explaining the two grammatical roles. |
| H11 | Miss | — | Night and day appear without the inference about human independence. |
| H12 | Miss | 4 | No passage clears 0.35. The reference itself is candidate 4. |
| H14 | Partial | 16 | The sole-route reading is challenged, but the financial scope of the verse is missing. |
| H17 | Miss | — | Results discuss disbelief without identifying the two parents. |
| H35 | Miss | — | The first term, glorification, is explained. The separate explanation of sanctification is missing. |

## Unrelated controls

Both profiles returned empty lists on every control. This tests the common similarity gate. Since both use the same floor and ordered candidates, these are 20 paired checks, not 40 independent successes. U19 nearly passed at 0.349706. The answerable H12 also fell below the floor at 0.349858. Both round to 0.350 at three decimals. Keep the full-precision comparison. Twenty controls cannot establish a general false-positive rate.

| ID | سؤال خارج نطاق المقالات | Best cosine | Current / B24 count |
| --- | --- | ---: | ---: |
| U01 | ما عاصمة أيسلندا؟ | 0.161435 | 0 / 0 |
| U02 | كم عدد الأقمار الطبيعية لكوكب المريخ؟ | 0.236327 | 0 / 0 |
| U03 | كيف أحول درجة حرارة من فهرنهايت إلى مئوية؟ | 0.186350 | 0 / 0 |
| U04 | من فاز بكأس العالم لكرة القدم عام ٢٠١٠؟ | 0.158342 | 0 / 0 |
| U05 | ما الرمز الكيميائي لعنصر التنغستن؟ | 0.161245 | 0 / 0 |
| U06 | كيف أفرز عمودا في جدول إكسل من الأكبر إلى الأصغر؟ | 0.180114 | 0 / 0 |
| U07 | كم وترا في آلة الكمان التقليدية؟ | 0.191273 | 0 / 0 |
| U08 | ما اسم مؤلف رواية مئة عام من العزلة؟ | 0.221412 | 0 / 0 |
| U09 | ما الفرق بين ذاكرة الحاسوب العشوائية والقرص الصلب؟ | 0.270677 | 0 / 0 |
| U10 | كيف أعد قهوة الإسبريسو باستخدام آلة منزلية؟ | 0.182834 | 0 / 0 |
| U11 | ما حدود حجم الملف المرفق في بريد جيميل؟ | 0.213755 | 0 / 0 |
| U12 | كيف أحسب طول الظل في برنامج رسم ثلاثي الأبعاد؟ | 0.267567 | 0 / 0 |
| U13 | كيف أضبط منبه الهاتف قبل موعد السحور بنصف ساعة؟ | 0.347379 | 0 / 0 |
| U14 | أي قدم يستخدمها ميسي غالبا لتسديد ركلات الجزاء؟ | 0.317293 | 0 / 0 |
| U15 | كيف أفعّل وضع الضيف في متصفح كروم؟ | 0.206557 | 0 / 0 |
| U16 | كم لتر ماء يحتاجه حوض أسماك أبعاده ٦٠ في ٣٠ في ٤٠ سنتيمترا؟ | 0.219185 | 0 / 0 |
| U17 | كيف أغير اتجاه الكتابة إلى اليمين في برنامج وورد؟ | 0.278894 | 0 / 0 |
| U18 | ما طريقة حجز تذكرة قطار الحرمين من تطبيق الهاتف؟ | 0.256936 | 0 / 0 |
| U19 | كيف أضيف التقويم الهجري إلى شاشة آيفون؟ | 0.349706 | 0 / 0 |
| U20 | ما أفضل إعدادات الكاميرا لتصوير القمر ليلة البدر؟ | 0.328436 | 0 / 0 |

## Sampling and grading

- From 267 live articles with active complete model-2 generations and matching chunk vectors, exclude the 20 earlier benchmark IDs and pilot IDs 64, 116, 124, 237 and 346. Sort the remaining 242 by ascending IOQS ID. Shuffle using Python 3.12 and `random.Random(20261226)`. Walk the list, skipping IDs adjacent to any accepted ID, until 20 are accepted. The articles have 327 indexed chunks. They were excluded from previous question authorship, not from search. Related articles and topics can still overlap between samples.
- Use early, middle and late indexed passages at zero-based indices floor(N/5), floor(N/2) and floor(4N/5) to create one question and key each. N is the article’s chunk count. Fix all 60 Arabic questions, source references, short answers and 20 controls before retrieval. Controls include ordinary factual and technical questions and out-of-scope requests sharing religious or article vocabulary.
- For each question use [search_candidates](../../src/retrieval/services/search.py) once and [select_passages](../../src/retrieval/services/selection.py) twice on the same 24 ordered candidates. Retrieval v1, model ID 2, text-embedding-3-large, 3,072 dimensions. Database sessions were read-only. The 80 new query embeddings were used in memory. No history, corpus or setting was changed.
- Apply the [original rubric](retrieval_60.md#scorecard). A complete answer scores 4 at rank one, 3 at ranks two or three, and 2 later or across two passages. Partial support scores 1 and a miss scores 0. Sum the 60 grades and divide by 24 for the score out of ten. Other passages earn credit when they express the answer. A heading alone is insufficient. Answers summarize article interpretations. They do not adjudicate the underlying claims.
- This is a source-informed evaluation by one assistant that wrote and graded the questions. The judgments are not blinded or independently labeled. All articles contribute three questions, and results from the same article can be correlated. The test evaluates retrieval rather than generated answers or latency.
- The CSV preserves candidate IDs, ordered results and scores, reference and credited links, token totals and review notes. Parallel lists are space-separated. Ranks start at one. Empty ranks indicate absence. For a repeat run, send only the question column. The frozen input SHA-256 was `e6bfb66360794e2cb77a959c75aec7eb51d37d10b7d5d77dfe3ec7ebe649c6c1` using UTF-8 lines of `reference_chunk|question_ar|answer_key_ar` followed by the 20 control questions alone, each with LF.

## All 60 article questions

Each result cell shows **grade · rank / credited chunk**. Grade 1 links to partial evidence only. Reference links identify the passage used to write the question. IDs and links describe this development snapshot and can expire after a rebuild.

### 1. [المقال الختامي: الصيام وشهر رمضان وليلة القدر — هل فهمنا ما أراد الله منا؟](https://diagnostics.rag-ai.org/articles/617)

IOQS 617 · Generation 1323 · 28 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H01 | بم اختلف استعداد مجتمع يوسف للمجاعة عن مجتمع المستنصر بالله؟ | غيّر الأول نمط حياته سبع سنوات قبل الأزمة، وقصرت الوقاية في الثاني فتفاقمت المجاعة. | [26790](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26790) | 4 · [1 / 26788](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26788) | 4 · [1 / 26788](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26788) |
| H02 | ما المفارقة التي تكشفها أرقام هدر الطعام في رمضان؟ | يصاحب الامتناع نهارا إفراط وهدر ليلا رغم غاية الانضباط. | [26799](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26799) | 4 · [1 / 26798](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26798) | 4 · [1 / 26798](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26798) |
| H03 | كيف يوضح مثال الدعاء بشفاء المرضى الفرق بين طلب الإجابة ومسؤولية الاستجابة؟ | نطلب الشفاء ونقصّر في الاستثمار في إنتاج العلاج. | [26807](https://diagnostics.rag-ai.org/articles/617/generations/1323/chunks/26807) | 1 · [2 / 23882](https://diagnostics.rag-ai.org/articles/425/generations/1146/chunks/23882) | 1 · [2 / 23882](https://diagnostics.rag-ai.org/articles/425/generations/1146/chunks/23882) |

### 2. [الجزء الحادي عشر (ب) من سلسلة الصيام  ﴿فَالْآنَ بَاشِرُوهُنَّ﴾ — تنظيم مجالات الانتفاع والانتقال بين أطوار الصيام](https://diagnostics.rag-ai.org/articles/608)

IOQS 608 · Generation 1314 · 30 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H04 | إذا كتب الله لقوم موسى الأرض فهل حصلوا على منفعتها بمجرد ذلك؟ | لا، كان عليهم مباشرة مقتضيات الدخول إليها. | [26555](https://diagnostics.rag-ai.org/articles/608/generations/1314/chunks/26555) | 0 · miss | 0 · miss |
| H05 | ما وظيفة كل من حرفي من في «الخيط الأبيض من الخيط الأسود من الفجر»؟ | الأولى للتمايز بين الخيطين والثانية تصل العلامة بالفجر. | [26564](https://diagnostics.rag-ai.org/articles/608/generations/1314/chunks/26564) | 1 · [1 / 26563](https://diagnostics.rag-ai.org/articles/608/generations/1314/chunks/26563) | 1 · [1 / 26563](https://diagnostics.rag-ai.org/articles/608/generations/1314/chunks/26563) |
| H06 | ما الذي يضيفه الأمر بإتمام الصيام لو قورن بالأمر ببدئه؟ | الإتمام يقتضي الاستيفاء وبلوغ الحد المقرر. | [26573](https://diagnostics.rag-ai.org/articles/608/generations/1314/chunks/26573) | 4 · [1 / 26457](https://diagnostics.rag-ai.org/articles/604/generations/1310/chunks/26457) | 4 · [1 / 26457](https://diagnostics.rag-ai.org/articles/604/generations/1310/chunks/26457) |

### 3. [الجزء التاسع ( أ ) من سلسلة الصيام  ﴿شَهْرُ رَمَضَانَ﴾ — المُتَعَيِّن وحالته وقيام المرجعية](https://diagnostics.rag-ai.org/articles/603)

IOQS 603 · Generation 1309 · 27 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H07 | لماذا ارتبط الإكمال بالعدة بينما ارتبطت الشهادة بالشهر في آية رمضان؟ | الشهر متعلق الشهادة والصيام والعدة وحدات الاستيفاء. | [26419](https://diagnostics.rag-ai.org/articles/603/generations/1309/chunks/26419) | 4 · [1 / 26457](https://diagnostics.rag-ai.org/articles/604/generations/1310/chunks/26457) | 4 · [1 / 26457](https://diagnostics.rag-ai.org/articles/604/generations/1310/chunks/26457) |
| H08 | كيف يؤثر إنزال القرآن في تنظيم المعرفة والقرار في شهر رمضان؟ | يعيد تنظيم المعرفة والقرار والعمل على أساس الهدى والبينات والفرقان. | [26427](https://diagnostics.rag-ai.org/articles/603/generations/1309/chunks/26427) | 4 · [1 / 26426](https://diagnostics.rag-ai.org/articles/603/generations/1309/chunks/26426) | 4 · [1 / 26426](https://diagnostics.rag-ai.org/articles/603/generations/1309/chunks/26426) |
| H09 | ما الفرق بين التكبير والشكر في ختام الحديث عن صيام رمضان؟ | التكبير إعلاء المرجعية والشكر حسن استخدام الهداية والموارد واستدامة نفعها. | [26435](https://diagnostics.rag-ai.org/articles/603/generations/1309/chunks/26435) | 3 · [2 / 26462](https://diagnostics.rag-ai.org/articles/604/generations/1310/chunks/26462) | 3 · [2 / 26462](https://diagnostics.rag-ai.org/articles/604/generations/1310/chunks/26462) |

### 4. [من الهوى إلى الفرقان: قراءة سياقية في آيات الظل والبحرين من سورة الفرقان](https://diagnostics.rag-ai.org/articles/380)

IOQS 380 · Generation 1103 · 9 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H10 | ما صلة مشهد الظل في سورة الفرقان بمن اتخذ هواه إلها؟ | السياق ينقل الإنسان من تحكيم الهوى إلى الفرقان. | [23219](https://diagnostics.rag-ai.org/articles/380/generations/1103/chunks/23219) | 4 · [1 / 23220](https://diagnostics.rag-ai.org/articles/380/generations/1103/chunks/23220) | 4 · [1 / 23220](https://diagnostics.rag-ai.org/articles/380/generations/1103/chunks/23220) |
| H11 | كيف يستدل بتعاقب النوم والنهار على حدود سلطان الإنسان على نفسه؟ | لا يملك نومه ونشوره استقلالا فلا يجعل هواه إلها. | [23222](https://diagnostics.rag-ai.org/articles/380/generations/1103/chunks/23222) | 0 · miss | 0 · miss |
| H12 | أي درس في مخالطة المختلفين يستخلص من تجاور الماء العذب والملح؟ | تجوز المخالطة مع حفظ التميز وعدم الذوبان أو التنازل. | [23225](https://diagnostics.rag-ai.org/articles/380/generations/1103/chunks/23225) | 0 · miss | 0 · miss |

### 5. [الجزء الثاني   من ﴿يُؤْلُونَ﴾ إلى ﴿يَتَفَرَّقَا﴾: لا طلاق شفهي ولا خلع في منظومة القرآن](https://diagnostics.rag-ai.org/articles/494)

IOQS 494 · Generation 1211 · 24 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H13 | هل يأتي عزم الطلاق قبل فرصة الفيء أم بعدها في سياق الإيلاء؟ | يأتي بعد زمن يتيح الفيء. | [24830](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24830) | 4 · [1 / 24815](https://diagnostics.rag-ai.org/articles/493/generations/1210/chunks/24815) | 4 · [1 / 24815](https://diagnostics.rag-ai.org/articles/493/generations/1210/chunks/24815) |
| H14 | هل تكفي عبارة «فيما افتدت به» وحدها لإثبات أن الخلع الطريق الوحيد لخروج الزوجة؟ | لا، يعالج السياق استرداد المال في حالة مخصوصة. | [24838](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24838) | 1 · [1 / 24837](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24837) | 1 · [1 / 24837](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24837) |
| H15 | ماذا تعدّ كلمة «مرتان» في آية الطلاق بحسب الكاتب؟ | مرات دخول العلاقة مسار الطلاق مع إمكان العودة، لا الألفاظ. | [24845](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24845) | 4 · [1 / 24844](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24844) | 4 · [1 / 24844](https://diagnostics.rag-ai.org/articles/494/generations/1211/chunks/24844) |

### 6. [قتل الغلام في سورة الكهف  ( قراءة في منع مسارٍ مُرهِق لا إزهاق نفسٍ بريئة )](https://diagnostics.rag-ai.org/articles/413)

IOQS 413 · Generation 1135 · 18 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H16 | ما دلالة حصول اللقاء بالغلام قبل تصرف العبد الصالح؟ | يفترض الكاتب أنه تبين باللقاء ما يكشف أثر استمرار الغلام في مهمته. | [23648](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23648) | 3 · [2 / 23659](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23659) | 3 · [2 / 23659](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23659) |
| H17 | على من يقع أثر الطغيان والكفر في عبارة «أن يرهقهما»؟ | يقع الإرهاق على الأبوين لا على الغلام وحده. | [23654](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23654) | 0 · miss | 0 · miss |
| H18 | ما التفسير البديل لإزهاق النفس في قصة قتل الغلام بسورة الكهف؟ | إيقافه عن خدمة أو موقع أو مسار يرهق والديه. | [23659](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23659) | 4 · [1 / 23658](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23658) | 4 · [1 / 23658](https://diagnostics.rag-ai.org/articles/413/generations/1135/chunks/23658) |

### 7. [المثال السابع :( المفعول به المحذوف )](https://diagnostics.rag-ai.org/articles/469)

IOQS 469 · Generation 1189 · 44 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H19 | ما الافتراضات الثلاثة التي ينتقدها البحث في عبارة حذف المفعول لإفادة العموم؟ | افتراض وجود مفعول ثم حذفه ثم كون الغرض التعميم. | [24440](https://diagnostics.rag-ai.org/articles/469/generations/1189/chunks/24440) | 4 · [1 / 25265](https://diagnostics.rag-ai.org/articles/520/generations/1236/chunks/25265) | 4 · [1 / 25265](https://diagnostics.rag-ai.org/articles/520/generations/1236/chunks/25265) |
| H20 | لماذا لا تكفي كاف «ودعك» لإثبات أن أصل «وما قلى» هو وما قلاك؟ | يفترض التقدير تماثل البناءين دون دليل رغم اختلاف النص. | [24454](https://diagnostics.rag-ai.org/articles/469/generations/1189/chunks/24454) | 4 · [1 / 24454](https://diagnostics.rag-ai.org/articles/469/generations/1189/chunks/24454) | 4 · [1 / 24454](https://diagnostics.rag-ai.org/articles/469/generations/1189/chunks/24454) |
| H21 | ما الطرف الذي يضطر تفسير آمنوا بمنح الأمان إلى إضافته في «آمنوا بالله»؟ | يضيف الناس كمتلقين للأمان مع أنهم غير مذكورين. | [24467](https://diagnostics.rag-ai.org/articles/469/generations/1189/chunks/24467) | 3 · [2 / 25294](https://diagnostics.rag-ai.org/articles/520/generations/1236/chunks/25294) | 3 · [2 / 25294](https://diagnostics.rag-ai.org/articles/520/generations/1236/chunks/25294) |

### 8. [﴿لَا أُقْسِمُ﴾: لماذا نفى الله الإقسام وأثبت القسم بالواو؟](https://diagnostics.rag-ai.org/articles/541)

IOQS 541 · Generation 1256 · 25 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H22 | كيف يكشف سياق «يحلفون بالله ما قالوا» مخالفة القول للحقيقة؟ | ينفون القول بالحلف ثم يثبت النص أنهم قالوا كلمة الكفر. | [25426](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25426) | 0 · miss | 2 · [6 / 25427](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25427) |
| H23 | هل ينفي افتتاح سورة البلد أهمية البلد أم الحاجة إلى الإقسام به؟ | ينفي الحاجة للإقسام لإثبات حقيقة خلق الإنسان في كبد مع بقاء دلالة البلد. | [25433](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25433) | 4 · [1 / 25433](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25433) | 4 · [1 / 25433](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25433) |
| H24 | هل يتوقف وجود القسم في سورة الفجر على أن يدركه ذو حجر؟ | الواو تؤدي وظيفتها والاختصاص بإدراك قيمة القسم. | [25441](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25441) | 4 · [1 / 25440](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25440) | 4 · [1 / 25440](https://diagnostics.rag-ai.org/articles/541/generations/1256/chunks/25440) |

### 9. [الجزء ( ٦ ) تعريف الصبر والصابرين](https://diagnostics.rag-ai.org/articles/366)

IOQS 366 · Generation 1090 · 7 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H25 | هل الصابر يوقف أداء واجبه إلى أن تتحسن الظروف؟ | يستمر في الواجب بلا وهن أو استعجال للنتائج. | [23126](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23126) | 4 · [1 / 23126](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23126) | 4 · [1 / 23126](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23126) |
| H26 | كيف يدخل الصبر في ميزان الغلبة عند مواجهة عدد أكبر؟ | ثبات وتنظيم للصف والقرار ومنع الفرار. | [23128](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23128) | 3 · [2 / 23128](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23128) | 3 · [2 / 23128](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23128) |
| H27 | هل يتنافى حزن يعقوب مع الصبر الجميل؟ | لا، المقصود ألا ينقلب الألم إلى تصرف مدمر. | [23130](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23130) | 4 · [1 / 23130](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23130) | 4 · [1 / 23130](https://diagnostics.rag-ai.org/articles/366/generations/1090/chunks/23130) |

### 10. [الأقدام في القرآن: ليست عضوًا مشخصًا بل موضع ثبات وأثر متقدّم](https://diagnostics.rag-ai.org/articles/550)

IOQS 550 · Generation 1265 · 10 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H28 | ما الرابط بين تثبيت الأقدام والربط على القلوب في سياق نزول الماء؟ | يجتمع الثبات الداخلي وثبات الموقف ولا يقتصر الأمر على الأرض. | [25615](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25615) | 3 · [2 / 25615](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25615) | 3 · [2 / 25615](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25615) |
| H29 | كيف يصير ما تقدمه اليد اليوم موضعا يقف عليه الإنسان غدا؟ | الفعل يتحقق باليد ويسبق صاحبه ثم يصير أساس موقفه ومصيره. | [25618](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25618) | 4 · [1 / 25617](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25617) | 4 · [1 / 25617](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25617) |
| H30 | لماذا وردت أرجلكم بدلا من أقدامكم في آية الغسل؟ | الرجل تشمل مجال الحركة والسعي والقدم موضع الارتكاز فيه. | [25621](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25621) | 3 · [2 / 25621](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25621) | 3 · [2 / 25621](https://diagnostics.rag-ai.org/articles/550/generations/1265/chunks/25621) |

### 11. [المثال الحادي عشر :  ﴿إِنَّ هَٰؤُلَاءِ ضَيْفِي﴾: حين يعجز النحو عن فهم دلالة المقام](https://diagnostics.rag-ai.org/articles/537)

IOQS 537 · Generation 1252 · 5 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H31 | لماذا لم يجمع لوط كلمة ضيف مع أن اسم الإشارة هؤلاء للجمع؟ | هؤلاء لعددهم وضيف للمقام الواحد في الضيافة. | [25402](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25402) | 4 · [1 / 25404](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25404) | 4 · [1 / 25404](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25404) |
| H32 | ما المسؤولية التي تعلنها ياء المتكلم في «ضيفي»؟ | يضع لوط ضيوفه في حمايته وذمته وحرمة بيته. | [25403](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25403) | 4 · [1 / 25403](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25403) | 4 · [1 / 25403](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25403) |
| H33 | على من يقع الخزي إذا تعرض ضيوف لوط للاعتداء؟ | يلحق صاحب الضيافة وحرمتها أيضا. | [25405](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25405) | 4 · [1 / 25404](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25404) | 4 · [1 / 25404](https://diagnostics.rag-ai.org/articles/537/generations/1252/chunks/25404) |

### 12. [وَإِذْ قَالَ رَبُّكَ لِلْمَلَٰٓئِكَةِ إِنِّى جَاعِلٌ فِى ٱلْأَرْضِ خَلِيفَةً](https://diagnostics.rag-ai.org/articles/582)

IOQS 582 · Generation 1292 · 4 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H34 | ما حدود حرية الخليفة الذي جعله الله في الأرض؟ | يختار داخل القوانين ويتحمل نتائج تشغيلها أو تعطيلها. | [26090](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26090) | 4 · [1 / 26093](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26093) | 4 · [1 / 26093](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26093) |
| H35 | كيف يتجاوز معنى «ونقدس لك» مجرد الشعور بالتعظيم؟ | حفظ المجال من التدنيس وما يعطل مقاصد النظام. | [26092](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26092) | 0 · miss | 0 · miss |
| H36 | هل كان سؤال الملائكة عن الإفساد وسفك الدماء اعتراضا أخلاقيا؟ | هو وصف لآثار إدخال كائن مختار في منظومة حتمية. | [26093](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26093) | 2 · [4 / 26091](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26091) | 2 · [4 / 26091](https://diagnostics.rag-ai.org/articles/582/generations/1292/chunks/26091) |

### 13. [من الإيناس إلى النداء](https://diagnostics.rag-ai.org/articles/430)

IOQS 430 · Generation 1151 · 12 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H37 | ما البديلان اللذان أراد موسى أن يعود بأحدهما إلى أهله من النار؟ | خبر أو قبس. | [23935](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23935) | 4 · [1 / 23934](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23934) | 4 · [1 / 23934](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23934) |
| H38 | ماذا تغير في دور موسى عندما نودي عند النار؟ | تحول من باحث عن خبر إلى متلق للخطاب. | [23939](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23939) | 3 · [2 / 23939](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23939) | 3 · [2 / 23939](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23939) |
| H39 | كيف تغير عبارة «إنه أنا الله العزيز الحكيم» فهم مصدر ما حدث عند النار؟ | ترد المراحل إلى الله فلا تكون النار أو البركة مصدرا مستقلا. | [23942](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23942) | 4 · [1 / 23942](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23942) | 4 · [1 / 23942](https://diagnostics.rag-ai.org/articles/430/generations/1151/chunks/23942) |

### 14. [المسيح الدجال: أعظم فتنة في الروايات… وأكبر غائب عن القرآن!](https://diagnostics.rag-ai.org/articles/576)

IOQS 576 · Generation 1287 · 11 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H40 | بم حذّر هود قومه بحسب سورة الشعراء في مقارنة المقال بروايات الدجال؟ | من العبث في البناء والبطش والتجبر دون نقل إنذار بالدجال. | [26000](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26000) | 4 · [1 / 26000](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26000) | 4 · [1 / 26000](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26000) |
| H41 | ما وجه المقارنة بين إحياء الموتى على يد عيسى وما يروى عن الدجال؟ | قيد القرآن إحياء عيسى بإذن الله بينما تصور الروايات مدعي الألوهية يعيد قتيلا للحياة. | [26003](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26003) | 4 · [1 / 26002](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26002) | 4 · [1 / 26002](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26002) |
| H42 | لماذا استشهد الكاتب بقصة يأجوج ومأجوج عند بحث غياب ذكر الدجال؟ | لإظهار أن القرآن تناول فتنا مستقبلية كبرى وذكر الردم وزواله. | [26006](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26006) | 1 · [1 / 26005](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26005) | 3 · [3 / 26006](https://diagnostics.rag-ai.org/articles/576/generations/1287/chunks/26006) |

### 15. [﴿وَاللَّائِي لَمْ يَحِضْنَ﴾: حين ساوى الموروث بين «لم» و«لا» فأدخل الصغيرات في أحكام الطلاق](https://diagnostics.rag-ai.org/articles/447)

IOQS 447 · Generation 1168 · 5 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H43 | ماذا تفيد «لم» في عبارة «واللائي لم يحضن» بالنسبة لتوقع الفعل؟ | تنفي حدوث ما دخل في الإمكان أو التوقع. | [24139](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24139) | 4 · [1 / 24139](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24139) | 4 · [1 / 24139](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24139) |
| H44 | لماذا يميز المقال بين تأخر الحيض وبين عدم بلوغ مرحلته أصلا؟ | في التأخر يكون الحيض متوقعا ولم يتحقق بخلاف من لم تبلغ مرحلته. | [24140](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24140) | 1 · [1 / 24142](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24142) | 3 · [3 / 24139](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24139) |
| H45 | ما الذي يحدد نهاية عدة الحامل إذا اختلف الحساب بالأشهر؟ | وضع الحمل هو المعيار. | [24142](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24142) | 4 · [1 / 24142](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24142) | 4 · [1 / 24142](https://diagnostics.rag-ai.org/articles/447/generations/1168/chunks/24142) |

### 16. [﴿وَاضْرِبُوهُنَّ﴾: هل أمر القرآن بضرب المرأة؟](https://diagnostics.rag-ai.org/articles/489)

IOQS 489 · Generation 1207 · 16 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H46 | لماذا استشهد الكاتب بجمع العظام وكسوتها لحما عند مناقشة معنى النشوز؟ | يستدل بننشزها على تقريب الأجزاء وربطها في بنية. | [24770](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24770) | 4 · [1 / 23626](https://diagnostics.rag-ai.org/articles/410/generations/1132/chunks/23626) | 4 · [1 / 23626](https://diagnostics.rag-ai.org/articles/410/generations/1132/chunks/23626) |
| H47 | كيف يستدل بما يأتي بعد «فضرب الرقاب» على معنى الإجراء في سياق الحرب؟ | الوثاق ثم المن أو الفداء يدلان على إحكام السيطرة على الحركة. | [24775](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24775) | 3 · [2 / 24775](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24775) | 3 · [2 / 24775](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24775) |
| H48 | هل تجعل عبارة «فإن أطعنكم» طاعة الزوج مطلقة بحسب المقال؟ | لا، تقيد الاستجابة بحالة النشوز التي استدعت الإجراءات. | [24779](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24779) | 4 · [1 / 24778](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24778) | 4 · [1 / 24778](https://diagnostics.rag-ai.org/articles/489/generations/1207/chunks/24778) |

### 17. [ناقة الله في ثمود](https://diagnostics.rag-ai.org/articles/398)

IOQS 398 · Generation 1120 · 13 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H49 | لماذا قرن التحذير من المساس بناقة الله بسقياها؟ | لحماية نظام توزيع المورد المتصل بها من التعطيل. | [23440](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23440) | 2 · [4 / 23439](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23439) | 2 · [4 / 23439](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23439) |
| H50 | كيف تجتمع قسمة مورد الحياة والاختبار الاجتماعي في قصة ناقة ثمود؟ | المورد له قسمة معلومة تختبر المجتمع وتظهر عاقبة التكذيب والعقر. | [23444](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23444) | 4 · [1 / 23444](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23444) | 4 · [1 / 23444](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23444) |
| H51 | ما اعتراض الكاتب على تفسير ناقة الله بسد مائي؟ | السد منشأة تنسب إلى بانيها بخلاف الإسناد الإلهي الخاص للناقة. | [23448](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23448) | 3 · [2 / 23448](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23448) | 3 · [2 / 23448](https://diagnostics.rag-ai.org/articles/398/generations/1120/chunks/23448) |

### 18. [الغضب واللعنة في القرآن](https://diagnostics.rag-ai.org/articles/417)

IOQS 417 · Generation 1138 · 10 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H52 | هل جاء الغضب بسبب الأكل من الرزق أم بسبب تصرف آخر في النعمة؟ | الغضب لتجاوز حد النعمة وتحويلها إلى طغيان. | [23707](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23707) | 4 · [1 / 23706](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23706) | 4 · [1 / 23706](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23706) |
| H53 | لماذا يناسب الوعيد باللعنة من افترى على الله كذبا في سورة هود؟ | نسبة الباطل إلى الله تزور المرجعية فتستوجب الإبعاد. | [23710](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23710) | 3 · [2 / 23710](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23710) | 3 · [2 / 23710](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23710) |
| H54 | إذا اجتمع الغضب واللعن في آية فما الذي يضيفه اللعن؟ | الغضب جزاء الخرق واللعنة تضيف الطرد والإبعاد. | [23713](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23713) | 3 · [2 / 23711](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23711) | 3 · [2 / 23711](https://diagnostics.rag-ai.org/articles/417/generations/1138/chunks/23711) |

### 19. [﴿حُدُودُ اللَّهِ﴾: لماذا قال ﴿فَلَا تَقْرَبُوهَا﴾ وقال ﴿فَلَا تَعْتَدُوهَا﴾؟](https://diagnostics.rag-ai.org/articles/514)

IOQS 514 · Generation 1231 · 18 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H55 | كيف تحمي حدود الله الحقوق إلى جانب منع التجاوز؟ | تحدد مجالات التصرف والمسؤولية وتقيم العدل. | [25164](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25164) | 4 · [1 / 25177](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25177) | 4 · [1 / 25177](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25177) |
| H56 | من يقدّر الخوف في «إلا أن يخافا» ثم «فإن خفتم» في آية الافتداء؟ | ينتقل من الطرفين إلى مخاطبين آخرين يقدرون حالهما. | [25170](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25170) | 0 · miss | 2 · [8 / 25170](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25170) |
| H57 | ما الفرق بين العلم بحدود الله وإقامتها وحفظها؟ | معرفتها ثم تفعيلها ثم صيانتها من التعطيل والاختراق. | [25175](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25175) | 3 · [2 / 25174](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25174) | 3 · [2 / 25174](https://diagnostics.rag-ai.org/articles/514/generations/1231/chunks/25174) |

### 20. [المثال الثالث: ﴿فَظَلَّتْ أَعْنَاقُهُمْ لَهَا خَاضِعِينَ﴾](https://diagnostics.rag-ai.org/articles/500)

IOQS 500 · Generation 1217 · 11 passages

| ID | السؤال | الجواب بحسب المقال | Reference | Current | B24 |
| --- | --- | --- | ---: | --- | --- |
| H58 | لماذا يعترض الكاتب على وصف «فظلت أعناقهم لها خاضعين» بالخروج عن الأصل النحوي؟ | النص سابق للتقعيد فلا تجعل القاعدة اللاحقة حاكمة عليه. | [24930](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24930) | 4 · [1 / 24937](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24937) | 4 · [1 / 24937](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24937) |
| H59 | كيف ينتقل المشهد من الأعناق إلى أصحابها في تعبير «فظلت أعناقهم لها خاضعين»؟ | الأعناق ترسم الصورة وخاضعين تسند الحالة إلى أصحابها. | [24933](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24933) | 4 · [1 / 24936](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24936) | 4 · [1 / 24936](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24936) |
| H60 | ما الذي تربطه اللام في «لها خاضعين» في سورة الشعراء؟ | تربط الخضوع بالآية التي أحدثت الأثر. | [24936](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24936) | 4 · [1 / 24933](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24933) | 4 · [1 / 24933](https://diagnostics.rag-ai.org/articles/500/generations/1217/chunks/24933) |
