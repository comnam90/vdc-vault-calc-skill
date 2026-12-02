---
name: veeam-knowledge-service
description: Searches and syncs the Veeam knowledge service, which serves two corpora - the Veeam support knowledge base (troubleshooting articles with KB ids, security advisories, CVEs) and the Veeam Help Center product documentation (reference documentation, scoped by product version). Use when answering questions about Veeam products such as Backup & Replication, Data Cloud, Backup for Microsoft 365, Veeam ONE or the Agents, including error messages, configuration steps, requirements and upgrade behaviour; when a question names a specific Veeam product version; when triaging an empty or surprising result from the service; or when building or refreshing a local index over the Veeam corpus. Covers version scoping, the shared Data Cloud namespace, section-level retrieval and incremental corpus sync.
---

# Veeam knowledge service

Two corpora behind one service. Pick the right one before searching:

| The question is | Corpus | Tools |
|---|---|---|
| "why is this broken", an error string, a CVE, a build number | **support KB** | `search_kb`, `get_article_section`, `get_security_advisories` |
| "how does this work", "what are the requirements", a procedure | **documentation** | `search_docs`, `get_doc_section`, `browse_docs` |

Incidents usually need both: the KB has the fix, the docs have the constraint that explains it. Search the KB first for anything that sounds like a failure — the docs describe how a feature is *supposed* to behave and will happily return a confident, useless answer.

Over MCP, tools are `veeam-kb:search_docs` and so on. Over HTTP the same operations are under `/api/v1/`; see [reference/rest.md](reference/rest.md).

## Where the service is

**Base URL: `https://knowledge.veeamiq.com`** for HTTP, with MCP on the same host at `/mcp`.

The service is deployed under whatever hostname its operator chose, so that URL is filled in when this skill is downloaded from a running deployment. If it still reads as a placeholder in double braces rather than a hostname, you have the repository copy and nobody has told you where the service runs: ask for the base URL rather than guessing at one.

## Version discipline

This is where wrong answers come from. The corpus holds several versions of the same page under the *same title and topic key*, so a version mismatch is invisible in the results.

1. **If the user names a version, pass it.** `search_docs(query=..., product="vbr", version="12")`. An explicit version overrides the latest-only default on its own — you do **not** also need `include_archived`.
2. **Pass it again on every follow-up fetch.** The version does not carry over from the search. `get_doc_topic` and `get_doc_section` each default to latest independently, so a correctly scoped v12 search followed by an unscoped fetch of the topic it found returns v13 — same key, same title, different content. This is the easiest way to get a wrong answer *after* doing the hard part right.
3. **If no version is named, you are getting the latest.** Say which version you answered from. Guidance changes materially between releases.
4. **`browse_docs` takes a version too.** Guides are restructured between releases, so the current tree shows branches that do not exist in an older one.
5. **"What changed when we upgrade?"** → `compare_doc_versions(topic_key, version_a, version_b)`. It returns sections added, removed and modified. Do not diff two full topics yourself.

**Before concluding a version has no documentation, check it has any content at all.** `list_doc_products` reports a topic count per version. Only crawled versions hold anything; the taxonomy lists every version Veeam ever shipped. A zero-count version returns `count: 0` for *every* query — that is the version being absent, not the subject being undocumented.

**Not every product is versioned.** Several publish no versions at all, and their topics carry `version_label: null` — correct, not missing data. Describe those answers as the current documentation rather than inventing a version number. A product can also advertise a version whose `topic_count` is 0 while holding its content unversioned, so scoping such a product by version returns nothing: check `unversioned_topics` on the product before deciding a version filter is the problem.

## The shared namespace

`product` is a URL namespace; `product_key` is a product inside it. These are usually the same thing — with one consequential exception.

**Veeam Data Cloud (`vdc`) is one namespace holding six separate products** (M365, Azure, AWS, Salesforce, Entra ID, Vault). Filtering `product="vdc"` for an M365 question returns Salesforce and Azure procedures that look plausible and are wrong.

- Asking about one Data Cloud product → `product_key="vdc-m365"`.
- This still includes the namespace's genuinely shared topics (sign-in, users and roles) by design.
- Confirm current keys with `list_doc_products` rather than assuming this list.

Every other product is one namespace, one product — `product="vbr"` is unambiguous.

## Retrieval: cover the answer space, then go deep

**One search does not map the answer space.** Recall shifts materially with phrasing. On the same corpus, same question and same filters, "backup retention policies" and "backup policy types" each surface a topic that "retention policy" and "how to configure retention" both miss — and that topic held the answer for a whole class of users. Before committing to an answer, run a second search using vocabulary the first result set taught you: the feature names, policy types and component names in those titles. It costs one request.

**Scan the topic keys for siblings.** Keys differing only in their last segment are variants of one procedure — `..._backup_create_flex` beside `..._backup_create_express`, or `..._windows` beside `..._linux`. The one you did not open is often ranked below the one you did. Fetch the sibling, or say in the answer that you did not. **Do not assume variants behave alike** — they exist as separate topics precisely because they differ, and "the other one presumably works the same way" is the assumption the split was created to prevent.

The same list usually carries each topic twice, once under `userguide` and once under `provider` — the tenant guide and the service-provider guide. For a question about what a customer does, prefer `userguide`.

Once you know what to read, go narrow. Topics run to thousands of words and every response repeats the full metadata block.

1. `search_docs` — section-level hits with a snippet, `toc_path` and an anchor. **Often already enough to answer.**
2. Need more from one topic → `get_doc_topic(topic_key, format="outline")` for headings and token counts.
3. Then `get_doc_section(topic_key, anchor)` for the one section you need.

Fetch a whole topic only when the outline shows it is small or you genuinely need all of it. The same ladder applies to the KB: `search_kb` → `get_article_section`.

**Anchors come from the outline or a search hit — never invent one.** Guessing `retention` where the real anchor is `backup-retention` returns an empty section, which reads like missing content rather than a wrong key. An empty section means the anchor is wrong.

**An empty outline is not an error.** It means the topic has no subheadings, which also means it is short. Fetch it whole.

## Citing an answer

Every hit carries what a citation needs. Use it:

- Link to the `url` field (a `helpcenter.veeam.com` or `veeam.com/kbNNNN` page). Never hand the user an API URL.
- **State the product version.** A Veeam link without a version is not actionable — the reader cannot tell whether it matches their deployment.
- For KB answers give the article id (`kb4822`), which is how Veeam support refers to them.

## Keeping a local copy in sync

Full workflow in [reference/sync.md](reference/sync.md). The essentials:

- `manifest` gives `topic_key` + `content_hash` per topic. **Diff hashes, then export only what moved.** Never re-pull the corpus.
- `since` filters on when the *service* noticed a change, not the document's own date. Use the service's clock as your watermark.
- Keep `include_archived` identical between manifest and export, or the diff reads as a mass deletion.
- Exports carry text and metadata, never embeddings — re-embed with your own model.
- Don't scrape helpcenter.veeam.com. That is what this service is for.

## Known sharp edges

Verified against the running service. Each of these has silently misled an agent.

- **Version filters fail over MCP.** `search_docs` and `get_doc_topic` reject `version="12"`: the value arrives as an int and fails validation. For a specific version, fetch the raw markdown over HTTP instead: `https://knowledge.veeamiq.com/docs/<product>/<version>/<docset>/<topic>.md`, for example `…/docs/vbr/12/userguide/immutability_capacity_tier.md`.

- **On an archived topic, check the `url` before you trust the content.** Every hit carries the source URL it was extracted from. If that URL's product and guide do not match what you asked for, the content is not what the title claims — archive attribution is less reliable than current-version attribution, and a mismatched page arrives looking entirely normal. `breadcrumb` is also more trustworthy than `docset_title` here.
- **`changes` is a feed, not a sync mechanism.** It is newest-first with no cursor, so a backlog longer than `limit` silently drops the *oldest* entries, and it carries no deletion signal. Use `manifest` as the source of truth.
- **A rejected parameter is telling you something.** An unknown filter returns 400 naming what the endpoint does accept, rather than a confident unfiltered 200. Read the message instead of dropping the filter.

## Checking your own work

Before answering, confirm:

- [ ] Right corpus for the question shape (failure → KB, behaviour → docs)
- [ ] Version the user named was passed to the search **and** to every follow-up fetch, or the version answered from is stated — or the product is unversioned and the answer says so
- [ ] A second search run with vocabulary learned from the first result set
- [ ] Hit list checked for sibling topic keys; any variant found is covered, or the answer says which variant it describes
- [ ] `product_key` used if the product is inside a shared namespace
- [ ] A zero-result scope checked for coverage before being reported as "no documentation"
- [ ] Citation is a customer-facing URL with a version, or a KB id

## Reference

- [reference/rest.md](reference/rest.md) — HTTP endpoints, parameters, response shapes
- [reference/sync.md](reference/sync.md) — the incremental export workflow in full
- [reference/taxonomy.md](reference/taxonomy.md) — how products, versions and doc sets fit together
