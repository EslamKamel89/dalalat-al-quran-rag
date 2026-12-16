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

### Ingestion implications

- `id` is the external article identifier and appears as a JSON integer in the sample. `name` is the title, and `description` contains either HTML or a placeholder. Convert HTML to readable text while preserving meaningful headings and paragraphs. Confirm content completeness and placeholder handling before embedding.
- The endpoint includes records with `enabled` equal to both `0` and `1`. Its upstream publication semantics remain unverified. The first release mirrors the flag and uses `deleted_at` for deletion eligibility. The exact semantics of `seq`, `series`, `parent`, `lang_id`, and the non-null forms of `created_by` and `file` remain unverified.
- Sample timestamps use UTC with six fractional digits. All sampled `deleted_at` values were null. Stable ID guarantees, ordering across crawls, incremental filters or change feeds, deletion and restoration behavior, and authoritative inventory coverage are unverified. The application rejects zero-total inventories and requires a validated nonempty listing for automatic deletion. Pagination checks cannot detect a consistently filtered listing.
- The sampled article records contained no canonical URL field. The paginator links address API pages. A verified public URL pattern or an implemented internal source route is needed for article citations.
