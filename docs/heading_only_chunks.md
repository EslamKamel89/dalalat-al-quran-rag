# Heading-only chunks in IOQS articles

On 2026-12-23, 12 of 6,406 active chunks across six articles contained exactly one heading. The first reported example was local article 280, chunk 6374. Job 1 ran `chunk_only` and job 2 ran `full`. Both completed successfully. These examples are for evaluating retrieval quality. A short heading can still carry useful information.

## Articles to revisit

Use the IOQS upstream ID and check the title and heading text against the snapshot. Local IDs and chunk IDs can change after a reset. Source edits can change offsets and chunk boundaries.

| IOQS ID | Local ID | Article title |
|---:|---:|---|
| 615 | 267 | المقال السادس: فرضية دلالية في قوله تعالى: ﴿وَأَذِّنْ فِي النَّاسِ بِالْحَجِّ﴾ |
| 622 | 274 | المقال التاسع من سلسلة الحج — الجزء الثاني حماية شعائر الله وتعظيمها وتفعيل وظائفها |
| 623 | 275 | المقال العاشر : تفسير الآية 97 من سورة المائدة ﴿جَعَلَ اللَّهُ الْكَعْبَةَ الْبَيْتَ الْحَرَامَ قِيَامًا لِلنَّاسِ﴾ |
| 624 | 276 | الحلقة الرابعة: الصلوة والزكوة في رسالة إسماعيل |
| 627 | 279 | المقال الحادي عشر : ﴿يَا أَيُّهَا الَّذِينَ آمَنُوا أَوْفُوا بِالْعُقُودِ﴾ |
| 628 | 280 | المقال الثاني عشر : ﴿فَاجْتَنِبُوا الرِّجْسَ مِنَ الْأَوْثَانِ وَاجْتَنِبُوا قَوْلَ الزُّورِ﴾ |

## Verified baseline

Each row matched one [extracted passage](../src/ingestion/services/passages.py#L115) by text and both offsets. Index is zero-based. Ranges use an exclusive end in the extracted passage text. The arrow points to the next nonempty passage type.

| IOQS ID | Chunk ID | Index | Range | Passage → next | Entire chunk content |
|---:|---:|---:|---|---|---|
| 615 | 5828 | 0 | [0, 27) | h1 → h1 | المقال السادس من سلسلة الحج |
| 615 | 5835 | 7 | [2602, 2657) | h2 → p | ثانيًا: ﴿بِالْحَجِّ﴾ — استنهاض القدرات بمضمون المسؤولية |
| 622 | 6141 | 0 | [0, 42) | h1 → h2 | المقال التاسع من سلسلة الحج — الجزء الثاني |
| 622 | 6201 | 60 | [29041, 29111) | h2 → p | تاسعًا: اختزال الشعائر في الطقوس — إحلال الشعيرة من خلال تحريف مفهومها |
| 623 | 6218 | 0 | [0, 27) | h1 → h2 | المقال العاشر من سلسلة الحج |
| 623 | 6219 | 1 | [29, 59) | h2 → h2 | تفسير الآية 97 من سورة المائدة |
| 624 | 6245 | 0 | [0, 32) | h2 → h1 | سلسلة إقامة الصلاة وإيتاء الزكاة |
| 627 | 6340 | 0 | [0, 31) | h1 → h1 | المقال الحادي عشر من سلسلة الحج |
| 627 | 6341 | 1 | [33, 87) | h1 → h2 | ﴿يَا أَيُّهَا الَّذِينَ آمَنُوا أَوْفُوا بِالْعُقُودِ﴾ |
| 628 | 6374 | 0 | [0, 31) | h1 → h1 | المقال الثاني عشر من سلسلة الحج |
| 628 | 6375 | 1 | [33, 106) | h1 → h2 | ﴿فَاجْتَنِبُوا الرِّجْسَ مِنَ الْأَوْثَانِ وَاجْتَنِبُوا قَوْلَ الزُّورِ﴾ |
| 628 | 6406 | 32 | [14116, 14214) | h2 → end | «﴿وَإِذْ بَوَّأْنَا لِإِبْرَاهِيمَ مَكَانَ الْبَيْتِ﴾ — تأسيس المرجعية وتطهيرها من الشرك والفساد». |

## Reproduce and evaluate

Run this read-only query to find candidates in the current active generations. Confirm each match against `extract_passages(article.cleaned_html)` before classifying it as a heading.

```sql
SELECT a.upstream_id, a.id AS article_id, c.id AS chunk_id,
       c.chunk_index, c.start_offset, c.end_offset, c.content
FROM articles AS a
JOIN document_chunks AS c ON c.generation_id = a.active_generation_id
    AND c.source_type = 'article' AND c.source_id = a.id
WHERE c.content = c.section
ORDER BY a.upstream_id, c.chunk_index;
```

Use these cases when comparing changes to [section-based chunk assembly](../src/ingestion/services/chunk_ranges.py#L21).

- **Nine opening headings.** Start with IOQS 628. Two h1 headings separated by empty paragraphs precede the h2 and body in chunk 6376. Check whether the opening headings stay with useful context when the full embedding input fits. Include the reversed h2 → h1 order in 624.
- **Two interior headings.** Inspect 5835 and 6201 with their following paragraphs. Measure the combined input before deciding whether a split was necessary. A rule for consecutive headings alone misses both.
- **One final heading.** Chunk 6406 has no following passage. Verify the last heading survives even when there is no body to attach it to.

For every case, check source order, text coverage, citation offsets and the [640-token budget including title and section](chunking_experiment.md). Compare retrieval results before adopting a merge policy. These counts describe the original snapshot.
