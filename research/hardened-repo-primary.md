# How /VmAgent sizes a hardened repository primary

Question (#22, map #21): which `/VmAgent` request sizes a VM/Agent primary backup on a local hardened repository (XFS block cloning, immutable) with no Vault anywhere, and which response field carries its storage?

Observed against the live public API, `https://calculator.veeam.com/vse/api`, on 2026-12-02 (`GET /ServerVersion` returned `1.0.0.0`). All inputs are synthetic. Units are TiB: the API labels them "TB" but is binary, as everywhere in this repo. Each experiment changes one field of today's `build_vm` payload (`vcalc.py vm --tb 31.9 --dry-run`) unless it says otherwise.

## Answer

- **One flag switches the primary to a block repository: `ObjectStorage: false`.** `useVDV` and `isCapTierVDCV` change nothing on their own, either way. For a clean request, also set them to `false`, but they don't move the figure.
- **The local storage is `totalStorageTB`.** It always equals the single `repoCompute.compute.volumes[]` entry with **`diskPurpose == 2`**. With Vault, today's primary is `diskPurpose == 3`. The `13` (capacity) and `4` (archive) entries are present and `0`.
- **`totalStorageTB` = restore points + workspace.** It is the sum of `restorePoints[].backupCapacity` plus `workspaceGB / 1024`. Object storage has `workspaceGB == 0`, and a block repository gets a working-space term. The web UI shows this term as "Working space".
- **`Blockcloning: true` is the XFS/ReFS fast-clone switch.** Synthetic fulls then cost an increment, not a full. Off, every weekly full is counted at full size.
- **Immutability adds no storage on a hardened repository.** `performanceTierImmutabilityTaxGB` is `0`. `immutablePerf` and `immutablePerfDays` only flip `isImmutable` on restore points, even when the lock is longer than retention. See [Known limit](#known-limit-immutability-longer-than-retention).
- **`blockGenerationDays` has no effect** on a block repository: 0, 10 and 30 give identical results.
- **GFS, growth and `--change` behave as they do for Vault,** including the 0.1% change floor.
- **No PUTs.** Every `transactions.*Tier.*MonthTransactions` is `0`.

Minimal request change from today's VM payload:

```json
{"ObjectStorage": false, "useVDV": false, "isCapTierVDCV": false,
 "Blockcloning": true, "immutablePerf": true, "immutablePerfDays": 30}
```

Of these, only `ObjectStorage` and `Blockcloning` move the number. Read `totalStorageTB`, or `volumes[diskPurpose==2].diskGB / 1024`, which is the same value.

## Web UI check

The VM Backup tab at `veeam.com/calculators/simple/vbr/machines` has an Advanced mode. Its options are 31.9 TB at 1% change, an 8 h window and 50% compression, with these settings:
- "Direct to object storage?" off;
- "ReFS/XFS?" on;
- "Enable immutability?" on, at 30 days;
- 30 dailies.

With them, the UI shows:
- **Repository 33.4 TB**;
- **42 restore points**, with the D42 full at 15.95 and increments at 0.16, and D1–D30 locked;
- **"Working space 10.93 TB"**.

These match the API's baseline below exactly. The UI also lists "Block generation period 10 days" as an input, but the API shows that it has no effect here.

The UI's own request wasn't captured, because the WebAssembly fetch didn't appear in the browser's network log. The mapping is therefore inferred from the UI labels and the matching figures: "Direct to object storage?" is `ObjectStorage`, "ReFS/XFS?" is `Blockcloning`, and "Enable immutability?" / "Immutability period" is `immutablePerf` / `immutablePerfDays`.

## Which flags matter

Baseline: 31.9 TiB, 1% change, 50% reduction, 30 days, immutability 30 days, no GFS.

| Change from today's Vault payload | `totalStorageTB` | Volume (`diskPurpose`) | Imm. tax GB | Workspace TiB | Points |
|---|---:|---|---:|---:|---:|
| none (Vault, today) | 22.968 | 3 | 1633.28 | 0 | 35 |
| `useVDV:false` only | 22.968 | 3 | 1633.28 | 0 | 35 |
| `isCapTierVDCV:false` only | 22.968 | 3 | 1633.28 | 0 | 35 |
| **`ObjectStorage:false` only** | **33.420** | **2** | **0** | **10.93** | **42** |
| `ObjectStorage`, `useVDV`, `isCapTierVDCV` all false | 33.420 | 2 | 0 | 10.93 | 42 |

Block repository (`ObjectStorage:false`), then one more field changed at a time:

| Change | `totalStorageTB` | Points sum | Workspace | Notes |
|---|---:|---:|---:|---|
| (baseline) | 33.420 | 22.489 | 10.93 | 42 points, fulls on D7, D14 … D42 |
| `Blockcloning:false` | 112.372 | 101.442 | 10.93 | six fulls at 15.95 each |
| `immutablePerf:false` | 33.420 | 22.489 | 10.93 | 0 points immutable |
| `immutablePerfDays` 7 / 14 / 31 / 35 / 45 / 60 | 33.420 | 22.489 | 10.93 | only the `isImmutable` count moves (7 / 14 / 31 / 35 / 42 / 42) |
| `immutableCap:false` | 33.420 | 22.489 | 10.93 | |
| `blockGenerationDays` 0 / 30 | 33.420 | 22.489 | 10.93 | no effect |
| `hyperVisor:1` | 33.420 | 22.489 | 10.93 | no effect |
| `backupWindowHours:4` | 33.420 | 22.489 | 10.93 | no effect on storage |
| `largeBlock:true` | 39.959 | 29.029 | 10.93 | same total as `ChangeRate:2` |
| `archiveTierEnabled:true` (+ GFS 5/12/3, Vault flags on) | 47.934 | 37.004 | 10.93 | ignored: no archive volume, same as GFS alone |
| `productVersion` 1 or 2 | — | — | — | HTTP 400, "The field ProductVersion is invalid." Only 0 is accepted |

### Retention chain

- **A block repository keeps one more weekly chain than Vault.** At 30 days the block repository holds 42 points (six weekly chains) where Vault holds 35. That is retention rounded up to whole forward-incremental chains.
- **14 days gives 21 points** (three chains), and 7 days gives 14.
- **60 days with 60-day immutability** gives 70 points and 37.886 TiB.

### Workspace

The working-space term doesn't depend on change, retention, immutability, GFS, block cloning or growth. It depends only on the source size and `Reduction`.

| `sourceTB` | `Reduction` | Workspace TiB |
|---:|---:|---:|
| 10 | 50 | 5.25 |
| 20 | 50 | 8.55 |
| 31.9 | 50 | 10.93 |
| 100 | 50 | 24.55 |
| 1000 | 50 | 99.55 |
| 31.9 | 0 | 0.00 |
| 31.9 | 80 | 17.488 |
| 31.9 | 50, growth 10% over 3 y | 10.93 |

Two things here look like engine quirks:
- **Workspace rises with `Reduction`,** from 0 at 0% to 17.49 at 80%. Better compression *increases* the working space.
- **Workspace ignores growth,** while the restore points grow.

A server-side change to either would move every hardened repository figure without touching the restore points. So the worked figures below record the split (points sum + workspace) next to each total, which lets a later drift be traced to one term.

## GFS, growth and change

- **GFS.**
  - 5/12/3 gives 47.934 (55 points: 37.004 points + 10.93 workspace).
  - Vault at the same GFS gives 37.483 (48 points).
  - Monthly and yearly points are block-cloned fulls, so each costs about one increment when `Blockcloning` is on. With `Blockcloning:false`, 5/12/3 gives 319.722.
  - Weeklies that fall inside the daily chain add nothing: 4/0/0 equals the baseline at 30 days.
  - GFS points never get `isImmutable: true`. Only the newest `immutablePerfDays` dailies do.
- **Growth.**
  - 10% over 3 years scales the restore points by 1.1³ (22.489 → 29.934, total 40.864). Workspace stays at 10.93.
  - With `GrowthRateScopeYears:0`, growth has no effect, as for Vault.
- **Change floor.** It is the same as `/VmAgent` with Vault:

| `ChangeRate` | `totalStorageTB` | Points sum |
|---:|---:|---:|
| 0 | 33.420 | 22.489 (read as 1%) |
| 0.05 | 19.232 | 8.303 (whole point set halves, full included) |
| 0.1 | 27.534 | 16.606 |
| 0.5 | 30.150 | 19.222 |
| 1 | 33.420 | 22.489 |
| 2 | 39.959 | 29.029 |

Vault shows the same step: 8.326 at 0.05 against 16.652 at 0.1. The existing `MIN_CHANGE = 0.1` rule therefore applies to a hardened repository primary unchanged.

## `restorePoints[]` and `transactions`

- **`restorePoints[]`.**
  - Every point has `pointType: "performanceTier"`, with no new tier name for a block repository.
  - Only the oldest full carries the full size. Block-cloned synthetic fulls (`isFull: true`) are counted at the increment size, for example 0.1595 at the baseline.
  - The web UI draws a separate 15.79 TB marker next to each synthetic full, but the API doesn't count it.
  - `isImmutable` is true on the newest `min(immutablePerfDays, points)` dailies.
  - The existing `--points` compact layout reads these fine, because they are the same shape as Vault performance-tier points. The workspace isn't a restore point, so a `--points` line that should add up to the total needs a separate `workspace` term.
- **`transactions`.** Every field is `0` under `performanceTierTransactions`, `capacityTierTransactions` and `archiveTierTransactions`.
- **`performanceTierImmutabilityTaxGB` and `capacityTierImmutabilityTaxGB`** are both `0`.

## Known limit: immutability longer than retention

VBR's hardened repository docs say the lock covers the whole active chain. They also say the count of the immutability period "starts from the moment the last restore point in the active backup chain is created" ([How Immutability Works](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html?ver=13)). Files can't be removed before their lock expires, so on a real repository a lock longer than retention keeps points past retention.

The engine doesn't model this:
- `days 7, immutablePerfDays 30` gives 28.954, the same as `days 7, immutablePerfDays 7` and as immutability off (14 points each).
- `immutablePerfDays 45` and `60` at 30 days equal the baseline.

The CLI has to handle this case: warn, reject, or pass it through as an under-estimate. That's an open question for the map, and it isn't decided here. Today's Vault rule `days >= immut` would avoid it if it's kept for the local target.

## Worked live figures

Each case is a diff from today's `build_vm` payload, plus `ObjectStorage:false, useVDV:false, isCapTierVDCV:false` (and `Blockcloning:true`, `immutablePerf:true`, which are unchanged). Defaults are 1% change, 50% reduction, 8 h window, block gen 10, 30 days, immutability 30 and no GFS. The local figure is `totalStorageTB`, which equals `volumes[diskPurpose==2]`. These are suitable for `tests/live_cases.json` once the CLI prints a local key.

| Case | Inputs | `totalStorageTB` | Points sum + workspace | Points (fulls) |
|---|---|---:|---|---|
| Baseline (matches the web UI's 33.4) | `sourceTB 31.9` | **33.42** | 22.489 + 10.93 | 42 (D7…D42) |
| GFS | `sourceTB 31.9`, GFS 5w/12m/3y | **47.93** | 37.004 + 10.93 | 55 |
| No block cloning | `sourceTB 31.9`, `Blockcloning:false` | **112.37** | 101.442 + 10.93 | 42 |
| High change | `sourceTB 31.9`, `ChangeRate 2` | **39.96** | 29.029 + 10.93 | 42 |
| Small source | `sourceTB 20`, `ChangeRate 2` | **26.75** | 18.20 + 8.55 | 42 |
| Larger, short retention | `sourceTB 100`, `ChangeRate 2`, days 14, immut 14, GFS 4w/12m/1y | **155.55** | 131.00 + 24.55 | 34 |
| Growth | `sourceTB 31.9`, growth 10% over 3 y | **40.86** | 29.934 + 10.93 | 42 |

## Method

- Every request was a `POST /VmAgent` with today's `build_vm` payload as the base. One field was changed at a time, and GFS was set through both `retention.gfs` and `Weeklies`/`Monthlies`/`Yearlies`, as `build_vm` does.
- Figures were read from:
  - `totalStorageTB`;
  - `repoCompute.compute.volumes[]`;
  - `workspaceGB`;
  - `performanceTierImmutabilityTaxGB`;
  - `transactions`;
  - the sum and flags of `restorePoints[]`.
- The web UI comparison was one manual run of the public VM Backup page with the baseline inputs.
