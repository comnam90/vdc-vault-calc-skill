# Keeping a local index in sync

## Contents

- When to sync rather than query
- Initial load
- The incremental cycle
- Choosing a watermark
- Deletions
- What the export does not contain
- Endpoints that look like sync mechanisms and are not

## When to sync rather than query

Query the service at runtime when answering questions. Take the corpus when you are building your own retrieval index, need offline access, or want to embed with your own model. Both are supported; they are not alternatives to each other.

## Initial load

```
GET /api/v1/docs/export
```

NDJSON, one topic per line, streamed rather than buffered. Scope it if you only need part of the corpus — `?product=vbr&version=13` — but **record the scope you chose**, because every later diff must use the identical one.

Each line carries `topic_key`, `title`, `url`, `markdown`, `content_hash`, `modified_at`, `last_changed_at`, the product/docset/version attribution, and a pre-split `sections[]` array.

**Chunk from `sections[]`, not by re-splitting `markdown` yourself.** The sections carry `heading_path`, `anchor` and `token_count`, so your chunks inherit the heading ancestry and stay aligned with the anchors the service's own URLs use — which means a citation from your index deep-links to the right place on the real page.

Store `topic_key → content_hash` alongside your vectors. That mapping is the whole basis of the incremental cycle.

## The incremental cycle

**1. Fetch the manifest.**

```
GET /api/v1/docs/manifest?product=vbr&version=13
```

One line per topic: `topic_key`, `content_hash`, `modified_at`, `last_changed_at`, and the attribution fields. It is roughly a twelfth the size of the equivalent export, which is the point.

**2. Diff hashes locally.** Compare each manifest `content_hash` against the hash you stored for that `topic_key`.

```
remote = {row.topic_key: row.content_hash for row in manifest}
local  = {topic_key: content_hash for everything you already hold}

changed = [k for k in remote if k not in local or remote[k] != local[k]]
deleted = [k for k in local if k not in remote]
```

`changed` covers both new topics and edited ones — a topic you have never seen
and a topic whose content moved need the same treatment, so there is no reason
to distinguish them. `deleted` is everything you hold that the service no longer
lists.

Fetch the full manifest for this, not a `since`-filtered one: `deleted` is
computed from what is *absent*, and a filtered manifest is missing almost
everything by design. The manifest is roughly a twelfth the size of the export,
which is what makes fetching it whole affordable; `since` belongs on the export
in step 3, where it saves real bytes.

**3. Fetch only what moved.**

```
GET /api/v1/docs/export?product=vbr&version=13&since=<watermark>
```

`since` filters server-side, so this is usually the cheapest route. For a precise hash-driven set that `since` does not express, fetch topics individually with `GET /api/v1/docs/topics/{topic_key}`; `export` has no per-topic filter.

**4. Re-embed only the changed topics.**

## Choosing a watermark

Use `last_changed_at` — when the service detected the change — not `modified_at`, which is the date Veeam prints on the page. They diverge routinely: a topic Veeam last edited in 2023 that this service first crawled last week has a 2023 `modified_at` and a recent `last_changed_at`. A watermark built from `modified_at` will miss almost everything.

`/api/v1/docs/stats` reports `last_successful_sync`, which is a safe watermark to carry between runs.

## Deletions

Absence from the manifest is the only deletion signal. This is why the manifest must be fetched whole rather than filtered by `since` — a `since`-filtered manifest cannot tell you what disappeared.

Keep the scope stable. Your first export, your first manifest, and every later
manifest and export must all carry identical `product`, `product_key`, `version`
and `include_archived` values. Change any of them between runs and the topics
that fall outside the new scope are absent from the manifest, which your diff
reads as a mass deletion — it will cheerfully empty most of your index.

## What the export does not contain

**Embeddings, deliberately.** The service computes and stores them internally to power semantic search, but never ships them: a vector is only meaningful to the model that produced it and would age silently in someone else's pipeline. Re-embed the exported text with whatever model you use.

There is no `include_embeddings` parameter. Passing one returns 200 with no extra fields, because unknown parameters are ignored — that is not evidence of support.

## Endpoints that look like sync mechanisms and are not

**`/api/v1/docs/changes`** is a "what moved lately" feed, and it is honest about
truncation but still not a sync mechanism.

It is newest-first and pages by keyset. The response carries `has_more` and, when
there is more, an opaque `next_cursor`. To consume a backlog without gaps: call
with `since`, process the page, and while `has_more` is true call again with
**identical filters** plus `cursor=next_cursor`. The cursor is bound to the filter
set, so replaying it against a different scope is refused rather than silently
restarting at page one.

Only advance your stored watermark once `has_more` is false. The newest rows are
on the *first* page, so stopping early and saving the watermark skips everything
you had not yet paged to.

It still carries **no deletion marker**, which is why it cannot replace the
manifest: absence from the manifest is the only way to learn a topic is gone.

**`/api/v1/docs/search`** is not a crawl substitute. It returns ranked sections, capped by `limit`, with no completeness guarantee.

**helpcenter.veeam.com** should not be scraped. Extraction, sectioning, version attribution and change detection are what this service already did.

## The support KB

The KB has no manifest/export pair. Track it with:

- `GET /api/v1/changelog?since=...` — per-change `kb_id`, `significance` and a summary of what actually changed.
- `GET /api/v1/articles?updated_since=...` — the article list.
- `GET /kb/{kb_id}.md` — the body.

`significance=major` marks changes where the guidance itself moved, which is the set worth re-reading rather than merely re-embedding.
