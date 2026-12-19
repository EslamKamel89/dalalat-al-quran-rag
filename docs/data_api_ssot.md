# Data API Source of Truth

This document records upstream IOQS observations. Articles are the first ingestion resource. The tags and verse explanation endpoints are pending discovery. The [database ERD](erd.dbml) defines which fields the local mirror stores, and the [specification](spec.md) defines how ingestion uses them.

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
