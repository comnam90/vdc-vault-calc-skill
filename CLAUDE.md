# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

This repo is a Claude Code plugin (and its own marketplace) that ships one skill, `vdc-vault-calc`. The skill drives the official Veeam calculator to get Veeam Data Cloud Vault and Vault Archive storage figures for VM/Agent and NAS/Object workloads. It does **not** give general sizing advice; it only knows how to drive the calculator correctly.

- `plugin/skills/vdc-vault-calc/scripts/vcalc.py` is a CLI written for AI agents. It calls the public calculator API (`https://calculator.veeam.com/vse/api`), which needs no auth.
- `plugin/` is the installable plugin, with its manifest at `plugin/.claude-plugin/plugin.json`. The marketplace at the root, `.claude-plugin/marketplace.json`, points to it with `"source": "./plugin"`.
  - Everything outside `plugin/` is for contributors only and never reaches plugin users: tests, CI, docs, the `veeam-kb` MCP in `.mcp.json`, and the project skills in `.claude/skills/`.
  - Anything placed at a plugin's root (`.mcp.json`, `hooks/`, `agents/`) gets installed for every user, so keep contributor tooling out of `plugin/`.

The main design goal is **token efficiency**. Raw API responses are about 4–8 KB, and the CLI turns them into a single `key=value` line. Keep default output that terse, and put anything bigger behind a flag (`--points`, `--raw`, `--format json`).

## Commands

Python 3, standard library only. There's no build step, no dependencies and no linter configured.

```bash
python3 -m unittest discover -s tests                                   # all tests (offline, use fixtures)
python3 -m unittest discover -s tests -k test_matches_web_ui_result     # one test
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py schema                   # flag/rule reference
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive --dry-run  # payload only
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive  # live: vault_tb=23.8 archive_tb=28.9
claude plugin validate .                                                # marketplace manifest
claude plugin validate plugin                                           # plugin manifest
claude --plugin-dir plugin                                              # try the plugin locally
```

`VCALC_BASE_URL` or `--base-url` points the CLI at another endpoint. Exit codes are 0 (ok), 2 (usage or validation, no API call made) and 3 (API or network error).

## Architecture

Every command runs as a list of **targets** (`Target` in `vcalc.py`): `TARGETS[cmd](args)` builds the primary, and `add_copies()` appends one target per `--copy`. `main()` is a pipeline: check every target, build every payload, send every request, then `render()`. Nothing is printed until every request succeeds, so exit 3 leaves stdout empty. Each target carries its own `args`, `block_gen` (from its platform) and unrounded `figures`; rounding happens only in `render()`, via `round_figures()` and the workload's rounding rules. Without `--copy`, errors and output are byte-for-byte what they were before copies existed (the golden tests guard this); with it, every line is labelled with its target.

**Backup copy jobs** (`--copy "k=v,…"`) are independent runs, one per target. The tables under "backup copy jobs" in `vcalc.py` say, per source workload, which spec keys are allowed (`COPY_KEYS`), which are source data and rejected (`SOURCE_DATA_KEYS`), which are rejected with a specific reason (`COPY_REJECTS`, e.g. archive keys on `nas`), what is inherited (`COPY_INHERITS`), which engine sizes the copy (`COPY_ENGINE`), and which rules check it (`COPY_PROBLEMS`, the engine's `problems_*` with spec key names). Omitted keys fall back to the engine's parser defaults (`copy_defaults()`). Extend those tables to add copies to another workload.

There are three workloads:
- `vm` posts to `/VmAgent`. `build_vm` mirrors the payload the calculator's Vault VM/Agent tab sends.
- `nas` posts to `/Unstructured`. `build_nas` mirrors the defaults of the Vault NAS/Object tab (change 0.5%, reduction 10%, `itemsCountM = int(tb)`, `repoMedia=1`, `calculatorMode=1`).
- `cloud` posts to `/PublicCloud`, the VB for Azure/AWS calculator, for those appliances backing up VMs straight to Vault. Its code is one self-contained block in `vcalc.py`.
  - The request is PascalCase and the response camelCase inside `{success, data}`. `vault_tb` is `data.vmResults.objectRes.capacityTB`.
  - The endpoint validates nothing and silently drops misspelled keys (`Immutable` instead of `Immutability` turns immutability off), so tests pin the exact payload.
  - Provider is `Type` 0 (Azure) or 1 (AWS); Google is never sent. The endpoint applies the appliance block generation itself (Azure 10, AWS 25), unlike VBR's 10/30.
  - `--platform` is required, `--immut` defaults to `--days` and may exceed it, `--archive` is rejected, and `--change` below 0.1 is rejected (0 is read as 1%, and below 0.1 the whole result scales down). `/VmAgent` has the same floor, so `vm` rejects it too (`MIN_CHANGE`); `/Unstructured` doesn't show it, so `nas` doesn't.
  - A `cloud` copy is a VBR backup copy job, so `COPY_ENGINE["cloud"]` is `vm`: it posts to `/VmAgent` at VBR block generation (10/30, via `engine_target`'s default, not `CLOUD_BLOCK_GEN`) and is checked with `validate_vm` (immut default 30, archive needs Azure). With `--points`, only the primary carries a `points_req`.

Things that aren't obvious from a single file:
- **Some results aren't fields in the API response.** VM `archive_tb` is the sum of `repoCompute.compute.volumes[diskPurpose==4].diskGB / 1024`, and capacity tier is `diskPurpose==13`. `vault_tb` is `totalStorageTB`. NAS `vault_tb` is `primaryRepo.objectCapacityTB.objCapacityFinalTB`.
- **`/VmAgent` and `/Unstructured` have no Vault, platform or copy-job fields.**
  - Vault is a set of flags (`useVDV`, `objectStorage`, `isCapTierVDCV`, immutability).
  - Azure vs AWS is expressed only as `blockGenerationDays` (10 or 30).
  - `/PublicCloud` is different: it takes the provider as `Type` (0 Azure, 1 AWS) and applies the appliance block generation itself (10 or 25).
  - There's no copy mode in the public API. `--copy` sizes each backup copy job target as its own run and sums the totals.
- **Validation is VBR's minimums, checked on the client before any API call.** The constants are at the top of `vcalc.py`:
  - Vault immutability at least 30 days (and `vm`/`cloud` retention at least 30), and Vault Archive immutability at least 180.
  - Archive move period at least 90 days.
  - Vault Archive also needs weeks ≥ 26, months ≥ 6 or years ≥ 1.
  - Vault Archive needs the Azure platform (an Azure-edition Vault performance tier), so `vm --archive --platform aws` is rejected.
  - Higher values are always allowed, so don't add upper bounds.
- **The NAS "archive copy" in the API is a disk repository, not Vault Archive.** That's why `nas` has no archive flag.
- **PUT units differ.** VM PUTs are in thousands, NAS PUTs are raw counts.
- **Units are TiB.** Vault is purchased and metered in TiB. The API labels everything "TB" but is binary (×1024), and storage scales in proportion to the input. `--tb` defaults to TiB; `--source-unit tb` converts decimal TB to TiB (÷`TB_PER_TIB`) in `main()` before validation and building the request. Output keys keep the `_tb` suffix to match the calculator's labels.

## Skill files

- `SKILL.md` (about 60 lines) loads every time the skill triggers, so keep it lean. It refers to the script as `${CLAUDE_SKILL_DIR}/scripts/vcalc.py`. That path must match the `allowed-tools` rule in its frontmatter, or users get a permission prompt on every run.
- `reference.md` is loaded on demand and holds how each result is calculated, how to read `--points` and `--raw`, units, and known limits.
- `vcalc.py schema` is the single source of truth for flags. Don't repeat flags in the skill files beyond the short key-flags line.

When CLI behaviour changes, update `SCHEMA`, SKILL.md and reference.md together, and bump `version` in `plugin/.claude-plugin/plugin.json`, because installed copies only update when it changes. Bump `VERSION` in `vcalc.py` (the User-Agent) to match; a test checks they agree. reference.md quotes specific live numbers, so recheck them against the API.

## Verifying behaviour

Always check behaviour against the live public API, which is the only source of truth for this repo. All examples are synthetic.
- `tests/fixtures/*.json` are real live responses. The VM fixture matches the calculator's web page (23.8 / 28.9). The NAS fixture is a 50 TiB run with default settings. The cloud fixtures (`cloud_azure.json`, `cloud_aws.json`) are `cloud --tb 31.9 --weeks 5 --months 12 --years 3` on each platform (37.5 / 39.9). `cloud_points_azure.json` / `cloud_points_aws.json` are the matching `/VmAgent` responses at block generation 10 / 25 (the hybrid `cloud --points` request), whose `totalStorageTB` equals the cloud figure.
- `tests/fake_transport.py` is the main test seam: `run_cli(argv, responses)` runs `main()` with `post` replaced by a fake that records every `(endpoint, payload)` and answers with fixtures chosen by endpoint. `tests/fixtures/golden/` pins exact dry-run and points output.
- A second NAS case was checked against the web page by hand: `nas --tb 818.55 --change 0.1 --immut 90 --days 180 --weeks 4 --months 12 --years 5 --growth 15.87 --forecast-years 5` gives 2195.7.
- The scheduled `live` workflow job re-runs these cases, one `vm` and one `cloud` copy case (`cloud --platform azure --tb 31.9 --weeks 5 --months 12 --years 3 --copy "weeks=5,months=12,years=3,archive"` gives 37.5, 23.8 / 28.9 and a total of 61.2), and both cloud fixture cases weekly (with `--points`, failing on `points_drift_tb`, so `/PublicCloud` still equals `/VmAgent` at 10/25 days), to catch the hosted calculator changing.
- Use the `veeam-kb` MCP (official Veeam docs, configured in `.mcp.json`, usage in the `veeam-knowledge-service` skill) to check what VBR, VB for Azure and VB for AWS support.
  - Its index can lag helpcenter.veeam.com by weeks.
  - Before changing a Vault rule or constant because of a doc, make one fetch of the page you're citing to confirm that sentence: `curl -sL '<url>?ver=13'`, then strip the tags and grep. WebFetch truncates those pages, which are about 1 MB of navigation.
  - This one-off check is the exception to the skill's "don't scrape helpcenter" guidance, because the index can lag.
- This repo is public. Cite only public API behaviour and official docs, never internal upstream source.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for this repo (via the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
