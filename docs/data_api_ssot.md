# Data API Source of Truth

This document records upstream IOQS observations. Articles are the first ingestion resource. See [verse explanations and tags](#verse-explanations-and-tags) for the other two endpoints. The [database ERD](erd.dbml) defines which fields the local mirror stores, and the [specification](spec.md) defines how ingestion uses them.

## Articles

### Request

`GET https://ioqs.org/control-panel/api/v1/get-mcp-articles/{limit}/{page}`

The path takes an article limit and a one-based page number. The live checks on 2026-12-08 used a limit of one. They returned HTTP 200 with `Content-Type: application/json` without credentials. The first response included `X-RateLimit-Limit: 60` and `X-RateLimit-Remaining: 59`. The rate-limit window and maximum page size are unverified.

```bash
curl --silent --show-error --fail --max-time 25 \
  'https://ioqs.org/control-panel/api/v1/get-mcp-articles/1/1'
```

### Response

Selected fields from the first response are shown below. The title is shortened and pagination links are omitted.

```json
{
  "current_page": 1,
  "data": [
    {
      "id": 1,
      "lang_id": 6,
      "name": "هندسة بناء المؤمن",
      "description": "---",
      "seq": 1,
      "series": 1,
      "parent": 0,
      "created_by": null,
      "enabled": 1,
      "file": null,
      "created_at": "2026-05-23T05:10:13.000000Z",
      "updated_at": "2026-05-23T05:10:13.000000Z",
      "deleted_at": null
    }
  ],
  "from": 1,
  "last_page": 439,
  "per_page": "1",
  "to": 1,
  "total": 439
}
```

The response also includes `path`, `first_page_url`, `last_page_url`, `next_page_url`, `prev_page_url`, and a `links` array. Each element of `links` has `url`, `label`, and `active` fields. The first page returned `prev_page_url: null`.

Use the HTTPS route and increment the page in the path. The returned `next_page_url` on page 1 used HTTP and appended `?page=2` to the page 1 path. Testing that path and query over HTTPS returned page 1 again.

| Requested suffix | Returned page | Article ID | Description | `enabled` |
| --- | ---: | ---: | --- | ---: |
| `/1/1` | 1 | 1 | Placeholder `---` | 1 |
| `/1/2` | 2 | 50 | RTL HTML, 1,649 characters | 0 |
| `/1/1?page=2` | 1 | 1 | Placeholder `---` | 1 |
| `/1/3` | 3 | 64 | RTL HTML, 224,159 characters | 0 |

On 2026-12-15, the Step 6 live check of `/1/1` returned one article and passed the client’s schema and pagination checks. The response reported `total: 369`, compared with 439 in the 2026-12-08 sample. A single page cannot establish which records changed or whether the listing covers all articles.

### Article HTML samples

On 2026-12-18, two randomly selected pages returned HTTP 200 with ten articles each. Both reported `total: 377`. These observations describe the saved responses. Page contents can change, and these samples cannot establish inventory coverage.

| Request | Original description characters | Paragraphs | Spans | Inline styles | Cleaned HTML characters |
| --- | ---: | ---: | ---: | ---: | ---: |
| [`/10/10`](https://ioqs.org/control-panel/api/v1/get-mcp-articles/10/10) | 327,871 | 248 | 712 | 1,018 | 80,437 |
| [`/10/17`](https://ioqs.org/control-panel/api/v1/get-mcp-articles/10/17) | 738,473 | 1,183 | 7,091 | 3,515 | 169,397 |

- Page 10 used styled spans inside and around paragraphs, 37 line breaks, 10 ordered lists and 9 unordered lists containing 47 list items. It contained the only explicit heading across both samples, an `h2`.
- Page 17 contained Word-style markup with 1,163 `o:p` elements, 1,352 `b` elements and 661 `u` elements. It also contained 6,780 `dir` and 1,498 `lang` attributes. Some direction and language metadata was attached to spans.
- Passage extraction needs paragraph and list boundaries even when headings are absent. Bold or underlined text alone does not establish a section boundary. Unwrap inline formatting without inserting spaces between adjacent text fragments, which can split Arabic words.

#### Sanitization experiment

The Step 7 experiment used `nh3==0.3.8` to retain structural elements and selected inline formatting, allow only `dir` and `lang` on retained elements, unwrap `span` and `o:p`, and discard executable content. Removing wrappers also drops attributes attached only to those wrappers.

HTML length fell from 1,066,344 to 249,834 characters (76.6%). For each of the 20 articles, Python’s `HTMLParser` produced identical concatenated text before and after cleaning once CRLF and CR line endings were normalized to LF. Paragraph counts also matched per article. These checks do not establish visual equivalence, correct citation offsets or safety against hostile input.

### Ingestion implications

- `id` is the external article identifier and appears as a JSON integer in the sample. `name` is the title, and `description` contains either HTML or a placeholder. Convert HTML to readable text while preserving meaningful headings and paragraphs. Confirm content completeness and placeholder handling before embedding.
- The endpoint includes records with `enabled` equal to both `0` and `1`. Its upstream publication semantics remain unverified. The first release mirrors the flag and uses `deleted_at` for deletion eligibility. The exact semantics of `seq`, `series`, `parent`, `lang_id`, and the non-null forms of `created_by` and `file` remain unverified.
- Sample timestamps use UTC with six fractional digits. All sampled `deleted_at` values were null. Stable ID guarantees, ordering across crawls, incremental filters or change feeds, deletion and restoration behavior, and authoritative inventory coverage are unverified. The application rejects zero-total inventories and requires a validated nonempty listing for automatic deletion. Pagination checks cannot detect a consistently filtered listing. Such a listing could trigger deletion of valid articles. Confirm complete coverage with IOQS and compare against an authoritative inventory. This external dependency does not block Step 7 completion or entry into Step 8.
- The sampled article records contained no canonical URL field. The paginator links address API pages. A verified public URL pattern or an implemented internal source route is needed for article citations.

## Verse explanations and tags

### Requests and pagination

On 2026-12-30, unauthenticated curl requests to pages 1, 2 and the reported last page of each endpoint returned HTTP 200 and `application/json`.

| Resource | HTTPS GET path under `https://ioqs.org/control-panel/api/v1/` | `total` | `last_page` at limit 10 | Last page |
|---|---|---:|---:|---|
| Verse explanations | `get-mcp-ayat/{limit}/{page}` | 6,236 | 624 | 6 records, IDs 6231–6236 |
| Tags | `get-mcp-tags/{limit}/{page}` | 382 | 39 | 2 records, IDs 792 and 793 |

```sh
curl -fLsS https://ioqs.org/control-panel/api/v1/get-mcp-ayat/10/1
curl -fLsS https://ioqs.org/control-panel/api/v1/get-mcp-tags/10/1
```

Both use the [article pagination envelope](#response). Records are in `data`. The fields `current_page`, `from`, `to`, `last_page` and `total` were integers. `per_page` was the string `"10"`. For both resources, `/10/1` returned positions 1–10 and `/10/2` returned 11–20. The first page had `prev_page_url: null` and the last had `next_page_url: null`.

Increment the one-based page number in the HTTPS path. The first page’s `next_page_url` used HTTP and kept the original path with `/10/1?page=2`. The query form was not tested for these resources.

### Nullable content

Accept JSON `null` for both `description` in tags and `explanation` in ayat. In the 2026-12-30 full scan, 67 of 382 tags had a null `description`. All 6,236 ayat had string values for `explanation`, but the field may also be null.

### Verse explanations

The 26 sampled records covered `1:1` through `1:7`, `2:1` through `2:13` and `114:1` through `114:6`.

| Field | Observed JSON type | Example or observation |
|---|---|---|
| `id` | integer | IOQS record ID `11` |
| `surah_name` | string | `سورة البقرة` |
| `verse_number` | integer | `4` within the surah |
| `verse_key` | string | `"2:4"` identifies the surah and verse |
| `explanation` | string | Arabic HTML with nested elements and inline formatting. [Allow null](#nullable-content). |
| `created_at` | null | Null in all 26 records |
| `updated_at` | string | `"2026-02-14T11:17:56.000000Z"` for ID 11 |

Use `verse_key` for the verse reference. The verse number restarts at each surah. The sample had no separate Quran text field.

### Tags

| Field | Observed JSON type | Example or observation |
|---|---|---|
| `id` | integer | IOQS record ID `31`. IDs have gaps. |
| `name` | string | `ظن/يظنون` for ID 31 |
| `description` | string or null | Arabic HTML for ID 31, null for ID 34 (`شهد/رأي`) |
| `created_at` | string | `"2022-07-07T13:06:57.000000Z"` for ID 31 |
| `updated_at` | string | `"2024-10-27T10:21:20.000000Z"` for ID 31 |

Of 22 sampled tags, 12 had a null `description` despite having a name. Preserve the full name, including any slashes. The sample does not establish whether slash-separated terms are aliases.

### Full scan of `updated_at` for change detection

On 2026-12-30, curl fetched every reported page with a limit of 500. Page numbers and record ranges matched the requests. Each resource’s distinct ID count matched its reported total.

| Resource | Pages | Distinct IDs | Null `updated_at` | Missing `updated_at` | Null `created_at` |
|---|---:|---:|---:|---:|---:|
| Verse explanations | 1–13 | 6,236 | 0 | 0 | 6,236 |
| Tags | 1 | 382 | 0 | 0 | 0 |

All 6,618 `updated_at` values parsed as UTC timestamps with six fractional digits. Null `created_at` values on ayat do not affect comparisons based on `updated_at`. A single scan cannot establish whether every future edit advances `updated_at` or whether the field will always be populated.

### Limits of the observations

Neither resource included `enabled`, `deleted_at`, a public citation URL or explicit relationships to other resources in the sampled records. These checks do not establish stable IDs across crawls, complete inventory coverage, deletion behavior or timestamp guarantees. The totals describe the sampled responses only.
