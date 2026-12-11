---
name: vdc-vault-calc
description: Drive the official Veeam calculator (calculator.veeam.com) to get Veeam Data Cloud Vault and Vault Archive storage figures (TiB) for VM/Agent or NAS/Object backups and Veeam Backup for Microsoft Azure / for AWS VM backups, including backup copy targets. Use when asked how much Vault/VDC Vault storage, archive tier storage, or immutability overhead a workload needs, e.g. "how much Vault for 40 TiB of VMs with 12 monthlies".
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py *) Bash(py -3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py *) Bash(python ${CLAUDE_SKILL_DIR}/scripts/vcalc.py *)
---

# VDC Vault calculator

This skill runs the official Veeam calculator; it does not give general sizing or architecture advice. Run `python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py` (Python 3, stdlib only). If `python3` is not found or opens the Microsoft Store (common on Windows), use `py -3` instead, then `python`, wherever this file says `python3`; if none runs Python 3, tell the user the skill needs Python 3 installed. It calls the public calculator API (https://calculator.veeam.com/vse/api) and prints **one line** (one per target with `--copy`, one per year with `--forecast-years`). Do not call the API directly or use `--raw` unless debugging; raw responses are ~8 KB.

## Pick the command
- VMs, physical/agent backups → `vm`
- VMs backed up to a local (on-premises) hardened repository on its own → `vm --repo hardened`. It prints `local_tb`, the local repository's storage, and `workspace_tb`, the working space already inside it. `local_tb` isn't Vault: never quote it or add it as Vault. Rules: `--immut` 7–9999 (default 7) and `--days` ≥ `--immut`, with no 30-day minimums. Without `--capacity`, `--platform` and archive flags exit 2. Topology A, a Vault backup copy of it: add `--copy` (below). Topology B, a SOBR with a Vault capacity tier: add `--capacity copy|move|both` (`--move-days 14`, move and both only; `--capacity-immut 30`, 30–999; `--days` ≥ 30 and ≥ `--capacity-immut`; `--platform` allowed). Its `vault_tb` is the capacity tier and counts as Vault; `local_tb` still doesn't. `--archive` adds Vault Archive behind it (rules below; `--archive-immut` is checked, not sent).
- File shares (NAS) or object storage buckets → `nas` (add `--type object` for buckets), e.g. `nas --tb 50 --months 12` → `vault_tb=74.2 vault_tb_m1=67.5 gfs_tb=13.5 puts_mo=910/2504`
- Azure VMs backed up by Veeam Backup for Microsoft Azure, or EC2 instances by Veeam Backup for AWS, straight to Vault → `cloud --platform azure|aws` (required). Say once that the figure is the object tier from the official VB for Azure/AWS calculator, because no calculator models Vault for these products directly.
```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py vm  --tb 31.9 --weeks 5 --months 12 --years 3 --archive
# vault_tb=23.8 archive_tb=28.9 immut_overhead_tb=1.6 puts_k_mo_perf=12711/3122 puts_k_mo_arch=2.5/3.33
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py cloud --platform aws --tb 31.9 --weeks 5 --months 12 --years 3
# vault_tb=39.9 platform=aws
```

## Key flags (defaults = web UI Vault tab)
`--tb` source size, TiB (required; `--source-unit tb` if decimal) · vm `--repo vault|hardened` · `--change` daily % (vm 1, nas 0.5) · `--reduction` compress % (vm 50, nas 10) · `--days 30` · `--weeks/--months/--years` GFS · `--immut 30` (hardened 7; not cloud) · `--platform azure|aws` · `--growth` % per year + `--forecast-years N` (sizing period: one `year=<y> gfs=<w>w/<m>m/<y>y` line per year, GFS capped at the points kept by then; `--migrated-years H` counts H years of existing backups as kept; with `--copy`, `target=<name> year=<y> ...` lines then `total year=<y>` per year; `--points` shows the final year only) · vm only: `--archive`, `--archive-days 90`, `--archive-immut 180`, `--standalone` · vm `--repo hardened` only: `--capacity copy|move|both`, `--move-days 14`, `--capacity-immut 30` · `--copy` (below). Run `python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py schema` for every flag, default and rule, only if these aren't enough.

## Sizing period (`--forecast-years N`: the CLI grows the source and caps GFS per year; never compute either yourself)
- **No sizing period in the prompt:** size full retention (no `--forecast-years`, don't ask; `--growth` then has no effect, so say it wasn't applied), and with GFS retention say so in the **first line** of the answer, before any other note and not in a closing caveat, e.g. "Sized for full retention: all 7 yearlies on today's 100 TiB. Give a sizing period (e.g. a 3-year term) to size it year by year."
- **Sizing period given:** "first year" → `--forecast-years 1`; "a 3-year term", "show year 1 and grow into years 2 and 3" → `--forecast-years 3`. An exception to the Rules line "use the defaults" (below): when GFS retention runs past the period (years > N, months > 12·N or weeks > 52·N) and the prompt doesn't say whether the backups are new or existing, ask one question before running: are these new backups starting now, or existing backups coming into Vault, and if existing, how many years of history? New → no `--migrated-years`; existing → `--migrated-years H`. Don't ask when the prompt already says; if it says existing but not how many years, ask for the years.
- **Report one row per year** from the `year=` lines, saying what each year sized from its `gfs=` (e.g. "Year 1 (5 weeklies, 12 monthlies, 1 yearly): …"). With `--copy`, give each year's targets, then that year's `total`. How to read them, and why they differ from the web UI's projection years: `${CLAUDE_SKILL_DIR}/reference.md` (Sizing period).
## Rules (VBR minimums, enforced before calling; higher is allowed; exit 2 = fix the inputs)
- Vault (every Vault target; the local hardened repository has its own rules, above): `--immut` ≥ 30 days (no `--immut` on a cloud primary, below); `--days` ≥ 30 and ≥ `--immut`, except nas: `--days` ≥ 1 and `--immut` may exceed it (the unstructured lock starts when retention marks versions for deletion, so it adds to retention); vm and cloud `--change` ≥ 0.1. Platform only changes block generation (Azure 10 days, AWS 30); AWS usually sizes slightly larger. If the user doesn't specify a value, use the defaults and say which ones you assumed.
- Vault Archive (`--archive`): `--archive-days` (move/offload period) ≥ 90, `--archive-immut` ≥ 180 (default 180), **and** one of weeks ≥ 26, months ≥ 6, years ≥ 1. Azure only: Vault Archive needs an Azure-edition Vault performance (or SOBR capacity) tier, so `--archive --platform aws` is rejected.
- `cloud`: no `--immut` (exit 2): VB for Azure / VB for AWS lock backups for their retention plus block generation, with no separate immutability period, so the CLI sends `--days`. If the user gives an appliance immutability period that differs from retention, say so and ask whether they mean that retention before running; never pass `--immut`. Block generation is the appliance's (Azure 10, AWS 25). No `--archive`: use a copy (below).

## Backup copy jobs (`--copy`, vm, nas and cloud)
Add one `--copy "k=v,..."` per backup copy job target (another region, a long-term copy). The CLI sizes each target as its own run, checks the Vault rules for each, and prints one `target=` line per target plus a `total` line. Report each target, then the total. A `vm --repo hardened` primary works too: its line has no platform, copies are always Vault, and `total` counts Vault only.
- **Keys:** `days weeks months years immut platform reduction`; vm and cloud also `archive archive-days archive-immut standalone` (`archive`, `standalone` take no value). NAS/Object has no Vault Archive, so `nas` and its copy specs take no archive keys; its GFS points add to Vault storage (`gfs_tb`).
- **Inherited:** size, change, growth, forecast and migrated years always (nas also type, items-m, sources); `reduction` unless set. Don't pass them in the spec.
- **Everything else the copy omits takes the CLI default, not the primary's value** (days 30, no GFS, immut 30, azure). Say so if it matters. Archive usually goes on the long-term copy.
- **`cloud` copies** are VBR jobs, sized and checked like `vm` (VBR block generation, Azure 10, AWS 30). They're the only route to Vault Archive for cloud VMs: `cloud ... --copy "months=12,archive"`. Mention the prerequisites in `${CLAUDE_SKILL_DIR}/reference.md` (Cloud to Vault Archive) when archive matters.

Example: a 30-day VM job, copied to a second Vault with 4 weeks, 12 months and 1 year:
```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/vcalc.py vm --tb 20 --change 2 --copy "weeks=4,months=12,years=1"
# target=primary platform=azure vault_tb=18.8 archive_tb=0.0 immut_overhead_tb=2.0 ...
# target=copy1 platform=azure vault_tb=29.8 archive_tb=0.0 immut_overhead_tb=2.0 ...
# total vault_tb=48.6
```

## Reading the output
| key | meaning |
|---|---|
| `vault_tb` | Vault storage required (the UI's headline "Storage required"); NAS `vault_tb_m1` is month 1, `vault_tb` steady state |
| `local_tb` | Local hardened repository storage, `workspace_tb` (working space) included; not Vault, never in `total` |
| `archive_tb` | Vault Archive storage (vm `--archive`, or a vm/cloud copy with `archive`) |
| `immut_overhead_tb` | Immutability overhead, already included in `vault_tb` (`capacity_tb`: capacity tier, only if present) |
| `puts_*` | API PUTs per month as first/steady (vm in thousands) |
| `platform` | the platform sized (cloud, a SOBR line, and every Vault `target=` line); the `cloud` primary prints no overhead or PUTs |

For how each number is calculated, what drives it, how to read `--points` and `--raw`, and known limits, read `${CLAUDE_SKILL_DIR}/reference.md`. Read it only when the user asks *why*, or before using `--points` or `--raw`. Round results to 0.1, matching the UI. **Units: Vault is purchased and metered in TiB, and every `*_tb` output is TiB.** Report results as TiB. `--tb` is taken as TiB, which is what VBR and Veeam ONE report even though they label it "TB". If the source figure is decimal TB (NAS array, storage vendor, cloud console, customer spreadsheet), add `--source-unit tb` and the CLI converts it. If you're unsure which unit the user's figure is in, ask: it changes the result by about 10%. Never compute results yourself (storage, growth, GFS caps): the CLI does. You may derive inputs from the user's data, such as totalling an export, but do it with a script (even a single MiB ÷ 1024²: never in your head), show the totals you used, and leave unit conversion to `--source-unit` or that script. Run that script as its own command, then run `vcalc.py` with the literal value it printed: never chain the two or use `$(...)`, which `allowed-tools` doesn't cover. When the user brings RVTools data, read **Source size from RVTools** in `${CLAUDE_SKILL_DIR}/reference.md` to derive `--tb`; never suggest RVTools unprompted. Unit details are in `${CLAUDE_SKILL_DIR}/reference.md` too. Add `--points` (vm, cloud) only if the user asks how restore points are laid out. It prints one compact line per tier, and `*` means immutable. Use `--format json` if you need to parse the result. Exit 3 is an API or network error: report it, don't guess numbers. If stderr has `HTTP 403` or a `network:` error that isn't a timeout, this environment most likely blocks `calculator.veeam.com` (common in claude.ai Chat and Cowork, where the org sets allowed domains): tell the user the fastest fix is to run the same request in Claude Code (the desktop app's Code tab or the `claude` CLI), where the plugin installs the same way, or else to have `calculator.veeam.com` added to the allowed domains, which on Team and Enterprise plans only an org owner can do. Report other exit-3 errors as they are. Pass on any `warning:` line on stderr to the user (e.g. a move window shorter than the hardened lock).
