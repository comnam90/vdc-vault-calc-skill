---
name: vdc-vault-calc
description: Drive the official Veeam calculator (calculator.veeam.com) to get Veeam Data Cloud Vault and Vault Archive storage figures (TiB) for VM/Agent or NAS/Object backups and Veeam Backup for Microsoft Azure / for AWS VM backups, including backup copy targets. Use when asked how much Vault/VDC Vault storage, archive tier storage, or immutability overhead a workload needs, e.g. "how much Vault for 40 TiB of VMs with 12 monthlies".
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py *)
---

# VDC Vault calculator

This skill runs the official Veeam calculator; it does not give general sizing or architecture advice. Run `python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py` (Python 3, stdlib only). It calls the public calculator API (https://calculator.veeam.com/vse/api) and prints **one line**. Do not call the API directly or use `--raw` unless debugging; raw responses are ~8 KB.

## Pick the command
- VMs, physical/agent backups → `vm`
- File shares (NAS) or object storage buckets → `nas` (add `--type object` for buckets)
- Azure VMs backed up by Veeam Backup for Microsoft Azure, or EC2 instances by Veeam Backup for AWS, straight to Vault → `cloud --platform azure|aws` (required). Say once that the figure is the object tier from the official VB for Azure/AWS calculator, because no calculator models Vault for these products directly.

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py vm  --tb 31.9 --weeks 5 --months 12 --years 3 --archive
# vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py nas --tb 50 --months 12
# vault_tb=74.2 vault_tb_m1=67.5 gfs_tb=13.5 puts_mo=910/2504
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py cloud --platform aws --tb 31.9 --weeks 5 --months 12 --years 3
# vault_tb=39.9 platform=aws
```

Run `python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py schema` for every flag, default and rule (~20 lines). Use it only if the flags below aren't enough.

## Key flags (defaults = web UI Vault tab)
`--tb` source size, TiB (required; `--source-unit tb` if decimal) · `--change` daily % (vm 1, nas 0.5) · `--reduction` compress % (vm 50, nas 10) · `--days 30` · `--weeks/--months/--years` GFS · `--immut 30` · `--platform azure|aws` · `--growth` % per year + `--forecast-years` · vm only: `--archive`, `--archive-days 90`, `--archive-immut 180`, `--standalone`.

## Rules (the CLI enforces them before calling; exit 2 = fix the inputs)
These are minimums VBR enforces; the user can choose higher values.
- Vault: `--immut` ≥ 30 days (vm and nas); `--days` ≥ 30 and ≥ `--immut`.
- Vault Archive (`--archive`): `--archive-days` (move/offload period) ≥ 90, `--archive-immut` ≥ 180 (default 180), **and** one of weeks ≥ 26, months ≥ 6, years ≥ 1. Azure only: Vault Archive needs an Azure-edition Vault performance tier, so `--archive --platform aws` is rejected.
- Platform only changes block generation (vm/nas: Azure 10 days, AWS 30 days); AWS usually sizes slightly larger.
- `cloud`: `--immut` defaults to `--days` and may exceed it; both ≥ 30. `--change` ≥ 0.1. No `--archive`: Vault Archive is only reached through a VBR backup copy job. Block generation is the appliance's (Azure 10, AWS 25).
- NAS/Object has no Vault Archive option; GFS points add to Vault storage (`gfs_tb`).
- If the user doesn't specify a value, use the defaults and say which ones you assumed.

## Backup copy jobs (one run per target)
A backup copy job to a second Vault (e.g. another region) is sized as **its own run**. The calculator has no copy mode.
- **Inherit from the source job:** `--tb`, `--change`, `--reduction`, `--growth`, `--forecast-years`, plus `--type`/`--items-m`/`--sources` for nas.
- **Override only what the copy specifies:** `--days`, `--weeks/--months/--years`, `--immut`, `--archive*`, `--platform`. Policy settings the user doesn't give for the copy fall back to the CLI defaults, not to the source job's values. Say so if it matters, e.g. the copy has no GFS unless asked.
- The copy's retention must still pass the Vault rules (days ≥ 30 and ≥ immut). Archive is usually set on the long-term copy, not the short-term primary.
- Report each target separately, then give the total.

Example: a VM job to AU East for 30 days, copied to AU Southeast with 30 days, 4 weeks, 12 months and 1 year of retention:
```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py vm --tb 20 --change 2 --growth 10 --forecast-years 3                                   # AU East
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py vm --tb 20 --change 2 --growth 10 --forecast-years 3 --weeks 4 --months 12 --years 1   # AU Southeast (copy)
```

## Reading the output
| key | meaning |
|---|---|
| `vault_tb` | Vault storage required (the UI's headline "Storage required") |
| `archive_tb` | Vault Archive storage (vm, with `--archive`) |
| `immut_overhead_tb` | Immutability overhead, already included in `vault_tb` |
| `capacity_tb` | Capacity tier (only if present) |
| `vault_tb_m1` | NAS: month-1 storage; `vault_tb` is steady state |
| `puts_*` | API PUTs per month as first/steady (vm in thousands) |
| `platform` | cloud: the platform sized (`cloud` prints no overhead or PUTs) |

For how each number is calculated, what drives it, how to read `--points` and `--raw`, and known limits, read `${CLAUDE_SKILL_DIR}/reference.md`. Read it only when the user asks *why*, or before using `--points` or `--raw`.

Round results to 0.1, matching the UI. **Units: Vault is purchased and metered in TiB, and every `*_tb` output is TiB.** Report results as TiB. `--tb` is taken as TiB, which is what VBR and Veeam ONE report even though they label it "TB". If the source figure is decimal TB (NAS array, storage vendor, cloud console, customer spreadsheet), add `--source-unit tb` and the CLI converts it. If you're unsure which unit the user's figure is in, ask: it changes the result by about 10%. Don't do the arithmetic yourself. Details are in `${CLAUDE_SKILL_DIR}/reference.md`. Add `--points` (vm) only if the user asks how restore points are laid out. It prints one compact line per tier, and `*` means immutable. Use `--format json` if you need to parse the result. Exit 3 is an API or network error: report it, don't guess numbers.
