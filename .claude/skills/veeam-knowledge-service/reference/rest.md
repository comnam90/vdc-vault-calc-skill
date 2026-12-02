# HTTP API reference

## Contents

- Base URL and discovery
- Documentation endpoints
- Support KB endpoints
- Shared filter semantics
- Response shapes
- Error and empty-result behaviour

## Base URL and discovery

The service is at **`https://knowledge.veeamiq.com`**. Every path in this file is relative to it, so `/api/v1/docs/search` means `https://knowledge.veeamiq.com/api/v1/docs/search`.

That URL is filled in when this skill is downloaded from a running deployment. If it still reads as a placeholder in double braces, you have the repository copy: ask for the deployment's base URL rather than guessing at one.

Fetch `https://knowledge.veeamiq.com/llms.txt` first: it is generated from live content and reports current counts and the taxonomy. `/docs/llms.txt` is the documentation half alone.

`/` is a human-readable landing page, not an API. `/openapi.json` is the full schema and `/health` returns `{"status":"ok"}`.

MCP clients reach the same operations over the streamable-HTTP mount at `/mcp`. Tool names map one-to-one onto endpoints:

| MCP tool | HTTP endpoint |
|---|---|
| `search_docs` | `GET /api/v1/docs/search` |
| `get_doc_topic` | `GET /api/v1/docs/topics/{topic_key}` |
| `get_doc_section` | `GET /api/v1/docs/topics/{topic_key}/sections/{anchor}` |
| `browse_docs` | `GET /api/v1/docs/browse` |
| `list_doc_products` | `GET /api/v1/docs/products` |
| `search_kb` | `GET /api/v1/search` |
| `get_article` / `get_article_section` | `GET /api/v1/articles/{kb_id}[/sections/{anchor}]` |
| `find_related` | `GET /api/v1/articles/{kb_id}/related` |
| `list_articles` | `GET /api/v1/articles` |
| `get_changelog` | `GET /api/v1/changelog` |
| `list_products` | `GET /api/v1/products` |
| `get_security_advisories` | `GET /api/v1/security-advisories` |

Arguments carry the same names in both. Two documentation tools have no HTTP
equivalent: `compare_doc_versions` (fetch both versions and diff them yourself)
and `find_related_docs` (the KB has `/related`, the documentation corpus does
not). Both exist over MCP only.

## Documentation endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/docs/search` | Section-level search. `query` required |
| `GET /api/v1/docs/topics/{topic_key}` | One topic; `format=markdown\|outline\|sections` |
| `GET /api/v1/docs/topics/{topic_key}/sections/{anchor}` | One section |
| `GET /api/v1/docs/browse` | Walk the TOC tree; takes `version` |
| `GET /api/v1/docs/products` | Taxonomy: products, sub-products, versions, doc sets |
| `GET /api/v1/docs/stats` | Corpus counts and last sync time |
| `GET /api/v1/docs/manifest` | NDJSON of `topic_key` + `content_hash` |
| `GET /api/v1/docs/export` | NDJSON of full topics |
| `GET /api/v1/docs/changes` | Newest-first change feed |
| `GET /docs/{product}/{version}/{docset}/{topic}.md` | Raw markdown at a stable URL; `latest` is accepted as the version |

`topic_key` contains slashes (`vbr/userguide/hardened_repository`) and the route accepts them unencoded.

## Support KB endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/search` | Section-level KB search. `query` required |
| `GET /api/v1/articles` | List by `product`, `type`, `updated_since` |
| `GET /api/v1/articles/{kb_id}` | One article; `kb4322` and `4322` both work |
| `GET /api/v1/articles/{kb_id}/sections/{anchor}` | One section |
| `GET /api/v1/articles/{kb_id}/related` | Related articles, under `links_out`, `links_in` and `similar` — there is no `related` key |
| `GET /api/v1/changelog` | What changed, with a summary per change |
| `GET /api/v1/security-advisories` | Advisories by `cve_id`, `product`, `min_cvss` |
| `GET /api/v1/products` | KB product taxonomy with article counts |
| `GET /kb/{kb_id}.md` | Raw markdown at a stable URL |

KB `product` filters take a **code** (`VBR`) or a name substring — a different vocabulary from the documentation's slugs (`vbr`). Call `/api/v1/products` for the codes; do not assume a docs slug works here.

`type` is one of `article`, `how-to`, `security`. Changelog entries carry a `significance` of `major`, `minor` or `editorial`; `major` means the guidance itself moved and cached answers may now be wrong.

## Shared filter semantics

**`mode`** — `hybrid` (default), `keyword`, `semantic`. Use `keyword` for exact strings: build numbers, CVE ids, verbatim error text, cmdlet names. Hybrid dilutes an exact match against semantic neighbours.

**`version`** — matches a version label from `/api/v1/docs/products`. An explicit version overrides the latest-only default by itself on search, manifest and export alike; `include_archived` is not additionally required. An unrecognised version returns zero rows rather than silently widening.

**`include_archived`** — defaults to `false`, meaning latest versions only. Set it when you want every version at once. Irrelevant when you name a version.

**`product` vs `product_key`** — see [taxonomy.md](taxonomy.md).

**`since`** — filters on when the service detected the change, not the document's own `modified_at`. A topic Veeam edited in 2023 that this service first saw last week is `since`-visible last week.

**Unknown parameters are rejected** with a 400 that lists what the endpoint accepts. A misspelt filter fails loudly rather than returning an unfiltered 200. Responses also echo the scope they applied, so you can confirm what was used.

## Response shapes

Search returns `{query, mode, filters, count, results[]}`. Each hit carries `topic_key`, `title`, `url`, `product`, `product_key`, `docset`, `version`, `is_latest`, `toc_path`, `snippet`, `score`, `matched_chunks`.

Responses name their payload after what it contains, not after the route: `/related` returns `links_out`/`links_in`/`similar`, and a single-section fetch returns `section`. Read the keys rather than assuming one named after the endpoint.

`format=outline` returns an `outline[]` of `{ordinal, heading, heading_path, level, anchor, token_count, is_navigational}` — the token counts tell you what a section will cost before you fetch it. `format=sections` returns `sections[]` with `markdown` per section. A single-section fetch nests the body under a `section` key, not at the top level.

Topic responses include `version_label`, `is_latest`, `is_archive`, `superseded_by`, `product_build`, `breadcrumb`, `content_hash` and `modified_at`. On archived topics `breadcrumb` is more reliable than `docset_title`.

## Error and empty-result behaviour

- An empty scope and an unmatched query are both `200` with `count: 0`. Distinguish them by checking version coverage in `/api/v1/docs/products`.
- `manifest` and `export` are streamed. A mid-stream failure surfaces as a truncated body, not a non-200 status, so check you received complete NDJSON lines.
- Missing topics and articles are `404` with a `detail` message.
