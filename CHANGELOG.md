# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- SKILL.md: derive inputs with a script even for a single MiB ÷ 1024², and run it as its own command before `vcalc.py`, passing the printed value as a literal. A chained or `$(...)` command falls outside the skill's `allowed-tools`. reference.md's RVTools section shows the one-line conversion for totals the user gives. Evals on Sonnet and Haiku showed Sonnet chaining the two (denied) and Haiku dividing by hand. No CLI change.

## [0.5.1] - 2026-12-08

### Changed

- reference.md: Reading `--points` explains that a GFS point takes the place of a daily slot (30 days with monthlies shows 34 dailies, then `M1`), and why the whole-week tail isn't immutable. The Known limits bullet **Daily chain without GFS** is now **Daily chain (whole weeks)**. It says the calculator assumes a weekly full even with GFS on, which matches VBR with weeklies but not with monthly or yearly GFS only. No CLI change.

## [0.5.0] - 2026-12-08

### Removed

- **Breaking:** `cloud --immut`. VB for Azure and VB for AWS lock backups for their retention plus block generation, with no separate immutability period, so `cloud` now always sends `--days` as the immutability (in the `--points` request too), and an explicit `--immut` exits 2. A `cloud` copy's `immut` key is unchanged: the copy is a VBR job. The skill asks which retention the user means when they give an appliance immutability period that differs from it.

### Added

- reference.md Known limits: **Daily chain without GFS.** The calculator lays out whole weeks of daily points (35 for 30 days), while a VBR job or backup copy job writing to Vault with no GFS is forever forward incremental and keeps N + 1, so `vault_tb` is off by −1 to +5 daily increments. No CLI change. The Retention chains sentence now says the calculator, not Vault, lays out 35.
- The skill derives `vm --tb` from an RVTools export: reference.md Units has a **Source size from RVTools** section (the per-VM rule, a totalling script, caveats, the VBR Data size cross-check, citations), and SKILL.md's arithmetic rule now limits results, not inputs (totalling an export with a script is allowed). No CLI change. Contributor-only, not part of the installed plugin: two eval cases (`rvtools-totals`, `arithmetic-rule-guard`).
- reference.md Known limits: VB for Azure / VB for AWS start a block generation per backup schedule type, while the calculator adds one, so `cloud` may undercount with GFS on.
- Contributor guardrails, none of them part of the installed plugin:
  - a `changelog` CI check that fails a PR without a `CHANGELOG.md` change, unless it carries the `skip-changelog` label (marketplace pins);
  - `docs/agents/research.md`, the convention for resolving wayfinder research tickets;
  - a `CODING_STANDARDS.md` rule that a reference.md claim says whether it's the calculator's behaviour or VBR's;
  - a `CLAUDE.md` note that Vault block generation is 10 days (Azure edition) and 30 (AWS edition), whatever the out-of-date 13.2 Block Generation page says.
- `GLOSSARY.md` defines **Forever forward incremental**, the chain VBR writes to Vault for a backup job or backup copy job with no GFS. Contributor docs, not part of the installed plugin.

### Changed

- The skill eval suite grades the skill's decisions only (it fires, the command and flags it builds, asking versus running): eval runs can't reach the calculator, so the two graders that needed figures are gone. Contributor tooling, not part of the installed plugin.

## [0.4.1] - 2026-12-08

### Changed

- Every target now checks that its numbers make sense before any request: `--weeks`, `--months`, `--years` and `--reduction` (and the same copy spec keys) of 0 or more, `--growth` above -100, and a `--window` above 0, plus for `nas` a `--change` of 0 or more and `--items-m` and `--sources` of 1 or more. Before, a negative GFS count or a zero window was sent to the calculator. These exit 2 like any other rule.
- Contributor tooling, not part of the installed plugin:
  - `tests/test_bounds.py` gives every numeric flag and copy spec key a tested floor, and fails when a new numeric flag has none;
  - `tests/test_docs.py` checks that `SCHEMA` and reference.md name every flag, and that `SCHEMA`, SKILL.md and reference.md list exactly what a copy inherits;
  - `evals/` holds a `claude plugin eval` suite for the skill's sizing period decisions, run by `tools/skill_eval.py`, which checks the CLI is logged in first;
  - CLAUDE.md points to a quick map of `vcalc.py`, and CODING_STANDARDS.md adds rules for lifted rules and skill decisions.

## [0.4.0] - 2026-12-04

### Changed

- **Breaking:** `--forecast-years N` is now the sizing period, not the calculator's projection years. For `vm` (Vault, a hardened repository or a SOBR), `nas` and `cloud`, it prints one line per year *y* = 1..N: `year=<y> gfs=<w>w/<m>m/<y>y <usual keys>`. Each year grows the source for *y* years and caps GFS at the points kept by then (weeks ≤ 52·*y*, months ≤ 12·*y*, years ≤ *y*), so 7 yearlies are no longer all sized against year-1 data. N is 1–10. `--format json` prints an array of rows with `year` and `gfs`, and `--dry-run` and `--raw` label each request `year=<y>`. Without the flag (or with `--forecast-years 0`), output and requests are unchanged. The year-N line matches the web UI's projection years only when the caps don't bite; the reference doc explains how to cross-check.
- The README lists the scenarios the skill sizes, and how to install it from the Claude desktop app.
- The marketplace listing describes each scenario, and the plugin's own description is short enough not to be cut off in the plugin UI.

### Added

- Skill guidance for a blocked calculator. When `calculator.veeam.com` can't be reached (exit 3 with `HTTP 403`, or a network error that isn't a timeout), the skill names Claude Code as the workaround, and an org owner's allowed-domain change as the alternative. The README notes the allowed-domain requirement for claude.ai Chat and Cowork.
- Skill guidance for the sizing period. SKILL.md maps "first year", "a 3-year term" or "grow into years 2 and 3" to `--forecast-years N`. When GFS retention runs past that period and the prompt doesn't say whether the backups are new or existing, the skill asks one question first (new backups, or existing ones with how many years of history for `--migrated-years`). With no sizing period it sizes full retention and says so in the answer's first line. It reports one row per year from each line's `gfs=`, and with `--copy` each year's targets and total.
- `--migrated-years H` (`vm`, `nas`, `cloud`) counts H years of existing backups brought into Vault at the start of the sizing period. With `--forecast-years N`, every year's GFS cap adds H (weeks ≤ 52·(*y*+H), months ≤ 12·(*y*+H), years ≤ *y*+H), while growth still runs 1..N. Copies inherit it, and setting it in a copy spec exits 2. It needs `--forecast-years` 1–10 and a value ≥ 0, otherwise exit 2. H at or above the GFS retention years sizes full retention every year, which is the calculator's own behaviour and the way to reproduce a web UI figure.
- `--forecast-years N` works with `--copy` for `vm`, `nas` and `cloud` primaries. Each copy inherits the grown source and caps its own GFS per year by the same rule as the primary. Output is grouped by year: one `target=<name> year=<y> gfs=<w>w/<m>m/<y>y …` line per target in declaration order, then `total year=<y> vault_tb=…` (plus `archive_tb` when any target archives). `--format json` returns one entry per year with its `targets` and `total`, and `--dry-run` and `--raw` label each request `target=<name> year=<y> path=<endpoint>`. Every target is checked for every year before any request. `--copy` output without `--forecast-years` is unchanged.
- `--forecast-years N` works with a SOBR primary (`vm --repo hardened --capacity`), with or without `--copy`: one line per year, capped and grown like any other target. A move window shorter than `--immut` still sends its local and real-window requests each year, and prints its stderr warning once, not once per year. `--dry-run` and `--raw` label those requests `year=<y> tier=<t>`. `total` still counts Vault only.
- `--points` works with `--forecast-years N`: it prints the final year's restore points only, after the year-N line (with `--copy`, after each year-N target, then `total year=N` and the legend). `--format json` puts `points` on the final year only. `cloud --points` sends its `/VmAgent` request every year, so any year's line can carry `points_drift_tb`.

### Fixed

- `nas` (primary and `--copy` specs) accepts `--immut` longer than `--days`, and `--days` from 1 (Vault sets no retention minimum). For unstructured data VBR starts the immutability countdown when retention marks old versions for deletion, so the lock adds to retention. Before, 30 days of retention with 180 days of immutability had to be sized as 180 days of retention, which overstated Vault (50 TiB: 128.2 instead of 94.5 TiB). `--immut` ≥ 30 still applies, and the `vm`, `cloud`, hardened and SOBR rules are unchanged. The web UI's NAS/Object tab still rejects immutability longer than retention, which reference.md notes.

## [0.3.0] - 2026-12-03

### Added

- `vm --repo hardened` sizes VM/Agent backups to a local hardened repository on its own. It prints `repo=hardened local_tb=… workspace_tb=…`: the local repository's storage, and the working space already inside it. The local figure is never Vault.
  - `--immut` defaults to 7 and accepts 7–9999 days. `--days` must be at least `--immut`, because the calculator adds nothing for the lock. The Vault 30-day minimums don't apply. The 0.1% change floor does.
  - `--platform` and the archive options exit 2 with `--repo hardened` unless it has a Vault capacity tier (`--capacity`, below).
  - `--points` adds a `workspace=<x>TB` term to the performance-tier line. `--format json`, `--dry-run` and `--raw` work as for plain `vm`.
  - `vm` without `--repo`, or with `--repo vault`, is unchanged.
- `vm --repo hardened --copy "…"` sizes a hardened repository primary with backup copy jobs to Vault (topology A), optionally with Vault Archive.
  - The primary line is `target=primary repo=hardened local_tb=… workspace_tb=…`, with no platform. Copy lines are unchanged.
  - `total` sums the Vault copies only: the local figure is never counted as Vault.
  - `--format json`, `--points`, `--dry-run` and `--raw` work as for any `--copy` run.
- `vm --repo hardened --capacity copy|move|both` sizes a SOBR with the hardened repository as its performance tier and Vault as its capacity tier (topology B). It prints `repo=hardened capacity=<policy> platform=<p> local_tb=… workspace_tb=… vault_tb=… immut_overhead_tb=…`, where `vault_tb` is the Vault capacity tier.
  - `--move-days` (default 14, move and both only) is the move window. A window shorter than `--immut` is sized with two requests: `local_tb` and `workspace_tb` (and the performance-tier points) come from a request with window `--immut`, because locked backups stay on the hardened repository until their lock expires, and every Vault figure from the real window. It's still one line, and stderr gets one `warning: <target>: --immut (N) > --move-days (M): …` line with exit 0. `--dry-run` and `--raw` label the two requests `tier=capacity` and `tier=performance`. `--capacity-immut` (default 30, 30–999) is the capacity tier's immutability. `--days` must be at least 30 and at least `--capacity-immut`.
  - `--platform` sets the capacity tier's block generation (Azure 10, AWS 30).
  - `immut_overhead_tb` is the calculator's capacity tier overhead, increment × (capacity immutability + block generation), the pre-13.2 model. Capacity tier PUTs aren't printed until they're verified.
  - `--archive` adds Vault Archive behind the capacity tier, and the line adds `archive_tb=… puts_k_mo_arch=…`. It needs `--platform azure`, and the usual archive rules apply; `--standalone` works. `--archive-immut` is checked but not sent, because the request's one capacity immutability field is the capacity tier's, and sending the archive's inflated it. Without `--capacity`, the archive options exit 2.
  - `--points` prints the performance line, then a `capacity(…)` line, then an `archive(…)` line with `--archive`. Tiers now always print in the order performance, capacity, archive, and a point the calculator returns with no flags prints as a mutable daily instead of `?`.
  - With `--copy`, the SOBR is `target=primary`, `total vault_tb` adds its capacity tier to the copies, and `total archive_tb` adds its archive.
- Contributor tooling. None of this is part of the installed plugin:
  - `tools/probe.py` sends vcalc's own requests with payload fields overridden, and prints chosen response fields, for researching calculator behaviour the CLI can't express; `--save PATH` writes a response body as a test fixture;
  - a hardened repository and SOBR section in `docs/agents/ui-check.md` (the order to set the Advanced controls, and which payload field each one sets), and a review rule that new request shapes are UI-checked;
  - request cases in `tests/live_cases.json`, run by the weekly live job, which pin the Vault rules the calculator itself enforces (two Vault Archive rejections) and the ones it accepts silently;
  - CLAUDE.md pointers to the pre-13.2 v13 docs and to the pages that govern SOBR immutability, plus a note in the `veeam-knowledge-service` skill on working around its broken version filter;
  - `CODING_STANDARDS.md` now allows a rule's upper bound where VBR documents one.
  - a `live-pr` CI job that runs the live cases on any pull request touching them, `vcalc.py` or `tools/probe.py`;
  - `tests/test_vcalc.py` now runs through the CLI entry point, like the other test modules;
  - a live case for SKILL.md's NAS example, plus notes on the slice version rule (CLAUDE.md) and on editing `live_cases.json` as text (`tests/README.md`).
  - a `CODING_STANDARDS.md` rule that a change lifting a limit removes every mention of it, including a contradicting Unreleased CHANGELOG bullet;
  - `docs/agents/ui-check.md`, a recipe for comparing a request with the web calculator in a browser, and a repo guardrail test that every output snippet the skill files quote is pinned by a live case.
  - `tools/probe.py --tier performance|capacity` picks one request of a split SOBR, so `--save` can capture either; live CLI cases take a `stderr` list (and fail on unexpected stderr), which pins the split warning; the UI-check rule now covers value relationships a lifted rule used to reject.

### Changed

- The marketplace now installs the plugin from the latest release tag (`v0.2.1`) instead of main. Before this, a new install got main's unreleased code under the current version number.
- The Vault Archive Azure-only error now names the setting to change: `(--platform azure)`, or `(platform azure)` in a copy spec.

## [0.2.1] - 2026-12-02

### Changed

- The skill now falls back to `py -3`, then `python`, when `python3` isn't found or opens the Microsoft Store, as it often does on Windows. All three launchers are pre-approved in `allowed-tools`, so the fallback doesn't trigger a permission prompt. If none of them runs Python 3, the skill tells the user to install it.
- The README and the plugin and marketplace descriptions now say that Python 3 is required and has to be installed first on Windows.

### Added

- Contributor guardrails. None of this is part of the installed plugin:
  - repo tests for SKILL.md's line budget and `allowed-tools` path, for the manifests, and for the CHANGELOG matching the plugin version (`tests/test_repo.py`);
  - one file of known-good live cases (`tests/live_cases.json`) that the weekly live job runs with `tests/live_cases.py`, including the copy examples the docs quote;
  - `CODING_STANDARDS.md` for reviewers, with CLAUDE.md slimmed to the facts the code doesn't show.

## [0.2.0] - 2026-12-02

### Added

- `cloud` command: sizes Vault as the direct target of Veeam Backup for Microsoft Azure or Veeam Backup for AWS VM backups, using the object tier of the official VB for Azure/AWS calculator (`/PublicCloud`). It prints `vault_tb=… platform=…`. `--platform azure|aws` is required, and block generation is the appliance's (Azure 10 days, AWS 25).
- `cloud` enforces the Vault rules before calling the API: `--immut` and `--days` at least 30 (`--immut` defaults to `--days` and may exceed it), and `--change` at least 0.1, because the calculator reads 0 as 1% and scales the whole result down below 0.1%. `--archive` is rejected with a pointer to a backup copy job.
- `cloud --points` prints the restore point layout in the `vm --points` format, from a second request to the VM calculator with the same policy, the Vault flags and the appliance's block generation (Azure 10 days, AWS 25). `vault_tb` still comes from the VB for Azure/AWS calculator. If the two disagree by more than 0.05 TiB, the output adds `points_drift_tb=<x>`. `--dry-run` and `--raw` show both requests. Without `--points`, only one request is made.
- `vm --copy "k=v,..."` (repeatable) sizes backup copy job targets in the same command. Each copy is its own run with its own retention, GFS, immutability, platform and archive settings. It inherits the source's size, change, growth and forecast, plus compression unless `reduction` is set; omitted policy keys take the CLI defaults, not the primary's values. Every target is checked before any request, with one error line per failing target, prefixed by its name and listing all its problems; copy rule errors name spec keys (`copy1: days must be >= 30 for Vault`). Output is one `target=<name> platform=<p> ...` line per target plus a `total` line, with matching JSON, `--points`, `--dry-run` and `--raw` forms. Output without `--copy` is unchanged.
- `nas --copy "k=v,..."` sizes NAS/Object backup copy job targets the same way, each as its own NAS/Object run checked with the NAS rules. A NAS copy also inherits the source's `type`, `items-m` and `sources`. NAS has no Vault Archive, so archive keys in a `nas` copy spec exit 2.
- `cloud --copy "k=v,..."` sizes a VBR backup copy job of VB for Azure / VB for AWS backups, the only route to Vault Archive for public cloud VMs. Each copy is a VM Vault run at VBR block generation for the copy's platform (Azure 10 days, AWS 30), not the appliance's 10/25, and is checked with the `vm` rules: `immut` defaults to 30, and archive keys are allowed but need `platform=azure`. It inherits the source's size, change, growth and forecast, and compression unless `reduction` is set. With `--points`, the primary keeps its hybrid points request and each copy prints its own VM response's points, with no extra request. The reference doc lists the cloud-to-archive prerequisites (VBR 13.1 with the 13.1 plug-ins, the appliance vault added as an external repository, encryption on the job and the archive tier).
- The weekly live check now also covers a VM job with a backup copy job to Vault + Vault Archive, the Azure and AWS `cloud` cases with `--points` (failing on `points_drift_tb`, to catch the VB for Azure/AWS calculator drifting from the VM calculator at 10/25 days), and a `cloud` job with a VBR backup copy job to Vault + Vault Archive.

### Changed

- `vm --archive --platform aws` now exits 2 with "Vault Archive needs an Azure-edition Vault performance tier" and makes no API call. VBR needs an Azure-edition Vault performance tier in front of Vault Archive, and the web UI hides archive for AWS.
- `vm --change` below 0.1 now exits 2, as it does for `cloud`. The VM calculator reads 0 as 1% and scales the whole result down below 0.1% (10 TiB at 0.01% gave 0.5 TiB). `nas` is unchanged, because the NAS calculator doesn't do this.
- The CLI's `User-Agent` now carries the plugin version (`vcalc/0.2.0`, was `vcalc/0.1`).

## [0.1.1] - 2026-12-02

### Changed

- The installable plugin now lives in the repository's `plugin/` folder, and the marketplace points to `./plugin`. The install commands are unchanged, and the skill's behaviour and output are unchanged.

### Added

- Contributor tooling. None of this is part of the installed plugin:
  - the `veeam-kb` MCP server for official Veeam documentation (`.mcp.json`) and its `veeam-knowledge-service` skill;
  - a domain glossary (`GLOSSARY.md`);
  - agent docs for the issue tracker, triage labels and domain docs (`docs/agents/`).

## [0.1.0] - 2026-11-16

### Added

- The `vdc-vault-calc` skill. It drives the official Veeam calculator to size Veeam Data Cloud Vault and Vault Archive storage, in TiB.
- `vcalc.py`, a token-efficient CLI with three commands:
  - `vm`: VM/Agent backups to Vault, with optional Vault Archive.
  - `nas`: NAS and object storage backups to Vault.
  - `schema`: a compact reference of every flag and rule.
- Checks on the client, before any API call, for the minimums VBR enforces:
  - Vault immutability of at least 30 days.
  - Vault Archive immutability of at least 180 days.
  - An archive move period of at least 90 days.
  - Enough GFS points for Vault Archive.
- Source sizes are read as TiB by default, and `--source-unit tb` converts decimal TB.
- Output options: `--points`, `--raw`, `--format json` and `--dry-run`.
- Exit codes: 0 for ok, 2 for usage or validation errors, 3 for API or network errors.
- Guidance for sizing backup copy jobs as separate runs.
- Plugin and marketplace manifests, so the repository installs as a Claude Code plugin.

[Unreleased]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.5.1...HEAD
[0.5.1]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/comnam90/vdc-vault-calc-skill/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/comnam90/vdc-vault-calc-skill/releases/tag/v0.1.0
