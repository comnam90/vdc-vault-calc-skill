# Products, versions and doc sets

## Contents

- The three levels
- Namespaces that hold several products
- Versions and what "archived" means
- Version coverage
- Doc sets
- Resolving what a user said to a filter

## The three levels

A documentation topic is identified by `topic_key`, which is `product/docset/topic` — for example `vbr/userguide/hardened_repository`. Around that sit three filter dimensions:

- **product** — the URL namespace (`vbr`, `vdc`, `vbo365`, `one`).
- **product_key** — a specific product inside a namespace that holds more than one.
- **version** — a product release label (`13`, `12`, `8`, `9.3`).

`GET /api/v1/docs/products` (MCP: `list_doc_products`) returns all of it. **Call it rather than assuming any of the values below**, which are examples of the shape, not a fixed list.

## Namespaces that hold several products

Most namespaces are one product. Veeam Data Cloud is the exception that causes wrong answers: `vdc` is a single URL namespace publishing six distinct products — Microsoft 365, Azure, AWS, Salesforce, Entra ID and Vault — each with its own `product_key` (`vdc-m365`, `vdc-azure`, and so on).

Consequences:

- `product="vdc"` returns all six. For a Microsoft 365 question that means Salesforce retention settings and Azure policy steps in your results, indistinguishable from correct hits unless you read the `product_key` on each.
- `product_key="vdc-m365"` returns that product **plus the namespace's shared topics** — sign-in, users and roles, and similar — which genuinely apply to every product in the namespace. This is intended, not leakage.
- The `vdc` namespace's own title names only one of its members, so the title is not a reliable guide to what the namespace contains. Read `product_keys` from the taxonomy.

Check `product_keys` on a taxonomy entry: empty means the namespace is a single product and `product` alone is unambiguous.

## Versions and what "archived" means

Each product has one latest version (`is_latest: true`) and any number of superseded ones. Superseded content lives in archive doc sets and is marked `is_archive: true` on the topic.

- **Default scope is latest only.** Every search, manifest and export excludes archives unless told otherwise.
- **Naming a version overrides that** on its own. `version=12` returns v12 whether or not you also pass `include_archived`.
- **`include_archived=true`** means "every version at once" and is what you want only when deliberately searching across releases.
- Archived topics carry `product_build`, the exact build the content describes — more precise than the version label, and worth quoting when a requirement is gated on a patch level.
- They also carry `superseded_by`, which is a **topic key**, not a URL. Fetch that key with no `version` to get the current equivalent. Because a topic key is version-independent, it usually equals the archived topic's own key — that is normal, not an error.

The same `topic_key` exists across versions with the same title. Nothing in a result set flags a version mismatch, which is why the version has to be an explicit decision rather than a default you inherited.

## Version coverage

The taxonomy lists every version Veeam ever published; only versions actually crawled hold content. Version entries report a topic count — check it before trusting an empty result.

A version with zero topics returns `count: 0` for every possible query. Reading that as "Veeam never documented this" is a false negative, and on a subject like immutability it is a consequential one. Report it as "this service does not hold that version" and say which versions it does hold.

## Unversioned products

Roughly a third of products publish no versions at all — the security plug-ins, the service-provider portal, and several of the Data Cloud namespaces. Their topics carry `version_label: null`. That is correct data, not a gap, and there is nothing to scope: describe the answer as the current documentation.

Watch for the mixed case. A product entry can list a version whose `topic_count` is 0 while the product's content sits in `unversioned_topics` — Veeam Data Cloud advertises `1.0` holding nothing while its topics are unversioned. Scoping such a product by version returns zero results and the version filter, not the corpus, is the problem. Check `unversioned_topics` on the product entry before concluding anything from an empty version-scoped search.

## Doc sets

A doc set is one published guide within a product: `userguide`, `cloud` (Cloud Connect), `provider` (service-provider guide), `em_rest` (REST API reference), and so on. Filter with `docset` when a question is clearly about one guide.

Some doc sets redirect into others when Veeam folds two guides together; those are excluded from results automatically.

Archive attribution is weaker than current-version attribution. On an archived topic, `docset_title` may name a different guide, and the product may be reported as the namespace's main product rather than the one that actually owns the page.

The `url` field is the ground truth — it is the page the content was extracted from. Before answering from an archived topic, check that its URL sits under the product and guide you asked for. A mismatch means the content is not what the title says it is, and nothing else in the response will tell you.

## Resolving what a user said to a filter

| The user says | Filter |
|---|---|
| "VBR", "Backup & Replication", "B&R" | `product="vbr"` |
| "we're on v12" | `version="12"` |
| "Veeam Data Cloud for M365", "VDC M365" | `product_key="vdc-m365"` |
| "Backup for Microsoft 365", "VBO", "VB365" | `product="vbo365"` — a **different product** from Data Cloud for M365 |
| "Veeam ONE" | `product="one"` |
| "the service provider console" | `product="vac"` |

The Backup for Microsoft 365 / Data Cloud for Microsoft 365 pair is the easiest to confuse: separate products, separate namespaces, different retention and policy models. Confirm which one the user means before answering, because both answers look plausible.

KB searches use a different vocabulary again — product **codes** such as `VBR`, from `/api/v1/products`. A documentation slug will not filter the KB.
