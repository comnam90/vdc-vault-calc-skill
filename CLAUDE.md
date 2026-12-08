# CLAUDE.md

## What this is

This repo is a Claude Code plugin, and its own marketplace. The plugin ships one skill, `vdc-vault-calc`, which drives the official Veeam calculator to get Veeam Data Cloud Vault and Vault Archive storage figures. It covers three workloads:
- VM/Agent and NAS/Object backups by VBR;
- VM backups by Veeam Backup for Microsoft Azure / for AWS;
- backup copy jobs of any of these.

The skill doesn't give general sizing advice.

- `plugin/skills/vdc-vault-calc/scripts/vcalc.py` is a CLI written for AI agents. It calls the public calculator API at `https://calculator.veeam.com/vse/api`, which needs no auth.
- `plugin/` is the installable plugin, and its manifest is `plugin/.claude-plugin/plugin.json`. The root marketplace `.claude-plugin/marketplace.json` points to it, pinned to the latest release tag.
  - Everything outside `plugin/` is for contributors only.
  - Anything placed at a plugin's root (`.mcp.json`, `hooks/`, `agents/`) installs for every user, so keep contributor tooling out of `plugin/`.

The main design goal is **token efficiency**. A raw API response is about 4–8 KB, and the CLI prints one `key=value` line per target. Review rules are in `CODING_STANDARDS.md`.

## Commands

Python 3, standard library only, with no build step and no linter.

```bash
python3 -m unittest discover -s tests          # offline: fixtures + repo guardrails
python3 tests/live_cases.py                    # live API: known-good cases (weekly CI, and PRs that touch them)
python3 tools/probe.py --set ObjectStorage=false --pick disk:2 -- vm --tb 31.9   # research: vcalc's request with overrides
python3 tools/skill_eval.py --runs 1          # skill behaviour evals (evals/); needs the claude CLI logged in
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py schema    # every flag and rule
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive --dry-run
claude plugin validate . && claude plugin validate plugin       # manifests
claude --plugin-dir plugin                     # try the plugin locally
```

- **Exit codes:** 0 ok, 2 usage or validation (no request sent), 3 API or network error (nothing printed).
- **Other endpoints:** `VCALC_BASE_URL` or `--base-url` points the CLI at one.
- **Tests:** `tests/README.md` describes the test seam (`fake_transport.py`), the fixtures and the live cases.

## Architecture

`vcalc.py` is about 1,300 lines. Map it with `grep -nE '^(def |class |[A-Z_]+ =)' plugin/skills/vdc-vault-calc/scripts/vcalc.py`, then read only the ranges you need.

Every command runs as a list of **targets**. The primary target comes from `TARGETS[cmd]`, and each `--copy` adds one more. `main()` checks every target, sends every request, and only then renders. A backup copy job is an independent run of its own target, configured per source workload by the `COPY_*` tables in `vcalc.py`.

`--forecast-years N` sizes every target once per year: `sized_targets` builds the primary and its copies per year *y* from `year_args` (source grown *y* years, each target's own GFS capped), tagged `Target.year`. Without copies each line and request label opens with `year=`; with copies, `render_year_groups` prints each year's target lines, then `total year=<y>`.

A target can send more than one request: `add_request` attaches extra ones (`cloud --points`, and a SOBR whose `--move-days` is below `--immut`). Each request supplies its own restore-point tiers and figures. `--dry-run` and `--raw` print one line per request, labelled `tier=` on a split, and `tools/probe.py --tier` picks one of them.

| Workload | Endpoint | Block generation (Azure / AWS) |
|---|---|---|
| `vm` | `/VmAgent`, mirrors the Vault VM/Agent tab | 10 / 30 (VBR) |
| `nas` | `/Unstructured`, mirrors the Vault NAS/Object tab defaults | 10 / 30 (VBR) |
| `cloud` | `/PublicCloud`, the VB for Azure/AWS calculator | 10 / 25 (appliance) |

A `cloud` copy is a VBR backup copy job, so it is sized on `/VmAgent` at 10 / 30.

`vm --repo hardened` swaps the primary's engine (`ENGINES` in `vcalc.py`): `hardened` sizes a local block repository (no block generation), and with `--capacity` the `sobr` engine adds a Vault capacity tier at 10 / 30. Their primaries are local (`Target.local`), so the line opens with no `platform=` and `local_tb` never counts in `total`.

Things that aren't obvious from the code:
- **Some results aren't fields in the API response.**
  - VM `archive_tb` is the sum of `repoCompute.compute.volumes[diskPurpose==4].diskGB / 1024`, and the capacity tier is `diskPurpose==13`.
  - VM `vault_tb` is `totalStorageTB`, except on a local primary: there `totalStorageTB` is the local tier (`local_tb`, `diskPurpose==2`), and a SOBR's `vault_tb` is `diskPurpose==13` with overhead `capacityTierImmutabilityTaxGB`.
  - NAS `vault_tb` is `primaryRepo.objectCapacityTB.objCapacityFinalTB`.
  - `cloud` `vault_tb` is `data.vmResults.objectRes.capacityTB`; its monthly capacity fields are wrong for AWS.
- **`/VmAgent` and `/Unstructured` have no Vault, platform or copy fields.**
  - Vault is a set of flags (`useVDV`, `objectStorage`, `isCapTierVDCV`, immutability).
  - Azure vs AWS is only `blockGenerationDays`.
- **`/PublicCloud` works differently.**
  - It takes a PascalCase request and returns a camelCase response inside `{success, data}`.
  - It takes the provider as `Type` (0 Azure, 1 AWS) and applies block generation itself, which can't be overridden.
  - It validates nothing and silently drops misspelled keys (`Immutable` instead of `Immutability` turns immutability off).
- **The CLI checks every Vault rule before any request.** The calculator enforces only two, both on `/VmAgent` with Vault Archive on. It returns HTTP 400 (which the CLI would report as exit 3) for an archive move period under 90 days, and for GFS that doesn't keep any point 180 days. Every other Vault rule, and every rule on `/PublicCloud` and `/Unstructured`, is accepted silently. The request cases in `tests/live_cases.json` pin this.
  - The minimums are constants at the top of `vcalc.py`, and `vcalc.py schema` lists the rules.
  - Vault Archive needs an Azure-edition Vault performance tier.
- **The change floor.** `/VmAgent` and `/PublicCloud` read a daily change of 0 as 1%. Below 0.1% they shrink the whole result, so `vm` and `cloud` reject `--change` below 0.1. `/Unstructured` doesn't do this.
- **The NAS "archive copy" in the API is a disk repository, not Vault Archive,** so `nas` has no archive flag.
- **PUT units differ:** VM PUTs are in thousands, and NAS PUTs are raw counts.
- **Units are TiB,** because Vault is bought and metered in TiB.
  - The API labels everything "TB" but is binary (×1024).
  - `--source-unit tb` converts decimal TB in `main()` before validation.
  - Output keys keep the calculator's `_tb` suffix.

## Skill files

- **`SKILL.md`** loads every time the skill triggers, so it has a line budget, which a test checks. It runs the script as `${CLAUDE_SKILL_DIR}/scripts/vcalc.py`, matching its `allowed-tools` rule.
- **`reference.md`** is loaded on demand. It explains how each result is calculated, how to read `--points` and `--raw`, the units, and the known limits.
- **`vcalc.py schema`** is the single source of truth for flags. The skill files keep only the short key-flags line.

When CLI behaviour changes:
- Update `SCHEMA`, SKILL.md and reference.md together.
- Bump `version` in `plugin.json` and `VERSION` in `vcalc.py`. Installed copies only update when the version changes.
- A spec that ships in slices with a release ticket bumps once, in that ticket. Each slice adds `## [Unreleased]` entries only.
- After tagging the release, set `ref` and `sha` in `.claude-plugin/marketplace.json` to the new tag and its commit. The marketplace installs the plugin from that commit, not from main, so merging to main releases nothing.
  - The pin gets no CHANGELOG entry: it is part of that release, and an `[Unreleased]` entry would land in the next release's notes. Label its PR `skip-changelog`, or the changelog check fails.

## Verifying behaviour

The live public API is the only source of truth, and all examples are synthetic.
- **Live figures in docs.** Any live figure the docs quote is a case in `tests/live_cases.json`. `test_repo.py` enforces it for quoted output snippets.
- **Web UI check.** Any payload flag combination no released command sends yet (e.g. archive on a SOBR), or a value relationship a lifted rule used to reject, is UI-checked before it's called verified: `docs/agents/ui-check.md`.
- **Skill behaviour.** A change to what SKILL.md has the agent decide (ask or run, which flags) gets a case in `evals/`, run with `tools/skill_eval.py`. Eval runs can't reach the calculator, so cases grade the decision, not figures. If it exits 2 because the CLI isn't logged in, ask the user to run `claude auth login`: subagents handed SKILL.md never test how the skill triggers or its `allowed-tools`.
- **Supported features.** Check what VBR, VB for Azure and VB for AWS support with the `veeam-kb` MCP. Its usage is in the `veeam-knowledge-service` skill.
- **Pre-13.2 v13 docs.** The `veeam-kb` index holds only the latest v13 (13.2). Earlier v13 pages are in `comnam90/veeam-docs-vbr-dump` (`docs/<topic>.md`, dated by commit). It holds the VBR user guide only, so VB for Azure / VB for AWS plug-in pages have no pre-13.2 copy. Check both before saying a VBR behaviour applies to the builds the plugin sizes.
- **Vault block generation** is 10 days on the Azure edition (like Azure Blob) and 30 on the AWS edition (like Amazon S3). The 13.2 Block Generation page lists Vault under "all other types" (10). That page is out of date, so don't change `BLOCK_GEN` because of it.
- **SOBR immutability** is split by tier across `immutability_performance_tier` (its scenarios cover object storage only), `hardened_repository_sobr`, `immutability_capacity_tier`, `gfs_immutability_sobr` and `block_gen`. Read the page for the tier in question. Block generation applies to object storage only.
- **Changing a Vault rule because of a doc.** The `veeam-kb` index can lag helpcenter.veeam.com by weeks. Fetch the cited page once to confirm the sentence: `curl -sL '<url>?ver=13'`, then strip the tags and grep. WebFetch truncates these pages.
- **Public repo.** Cite only public API behaviour and official docs.

## Agent skills

- Issue tracker: GitHub Issues via `gh`. See `docs/agents/issue-tracker.md`.
- Triage labels: see `docs/agents/triage-labels.md`.
- Domain docs: `GLOSSARY.md` and `docs/adr/`. See `docs/agents/domain.md`.
