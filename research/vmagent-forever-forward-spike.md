# Can `/VmAgent` lay out a forever-forward chain?

Answers issue #76 (map: #74). Every figure below was observed against the live
public API (`POST https://calculator.veeam.com/vse/api/VmAgent`) on
2026-12-08, using `vcalc.py`'s own Vault `vm` payload (as `tools/probe.py`
builds it) with fields overridden. All inputs are synthetic: `--tb 10`,
`--change 1`, `--reduction 50`, so one daily increment is 0.05 TiB and the full
is 5.0 TiB, unless a row says otherwise. This ticket only measures. It changes
no code and decides nothing about using a mapping.

## Short answer

- **The daily chain is always whole weeks: points = 7 x ceil(`days` / 7).**
  The calculator lays out a forward-incremental chain with a synthetic full
  every 7th day (block-cloned, so only the oldest full is full size). 30 days
  gives 35 points, 45 gives 49, 60 gives 63, 90 gives 91 and 180 gives 182.
- **No input yields exactly N points for N = 30/45/60/90/180.** Of the fields
  tried, only `days` changes the count downwards (`ObjectStorage=false` adds a
  week), and only multiples of 7 give N = `days`. No request field
  switches the chain to forever-forward (table below).
- **Closest found ("lock padding"):** send `days = 7 x floor(N/7)` and
  `immutablePerfDays = N`. Its `totalStorageTB` equals
  `full + (N - 1) x inc + blockGen x inc` (hand arithmetic from the
  calculator's per-point sizes; the calculator never returns this figure for
  N = 30) exactly, for every N tested, on Azure (10) and AWS (30) block
  generation and at 1% and 3% change. It does that by moving the missing
  increments into the immutability overhead. So the point list (28, not 30)
  and the `immut_overhead_tb` split are wrong, and with any GFS the
  performance-tier total no longer matches either (`archive_tb` is unchanged;
  see below). It is a figure match on GFS-free policies only,
  not a forever-forward layout.

## How the calculator lays out the chain

`vm --tb 10 --days 30` (Azure, no GFS), `--points`:

```
performance(35pts,6.7TB): D1-D30x0.05* D31-D34x0.05 D35x5.0
```

The raw `restorePoints` mark `isFull: true` on D7, D14, D21, D28 and D35. Only
D35 is 5.0 TiB, the others are 0.05 (block-cloned synthetic fulls). Retention
keeps the whole oldest week until the next synthetic full ages out of `days`,
so the chain holds up to 6 points more than `days`.

Two `days` fields exist in the payload: top-level `days` drives the layout and
`retention.days` is ignored (`days=30, retention.days=28` gives 35 points;
`days=28, retention.days=30` gives 28).

## `days` sweep (Azure, `--immut 30`, no GFS)

`vault_tb` = `totalStorageTB`; overhead = `performanceTierImmutabilityTaxGB / 1024`.

| days | points | fulls flagged | vault_tb | overhead |
|---:|---:|---:|---:|---:|
| 28 | 28 | 4 | 6.95 | 0.60 |
| 29 | 35 | 5 | 7.25 | 0.55 |
| 30–35 | 35 | 5 | 7.20 | 0.50 |
| 36 | 42 | 6 | 7.55 | 0.50 |
| 42 | 42 | 6 | 7.55 | 0.50 |
| 43–49 | 49 | 7 | 7.90 | 0.50 |
| 56 | 56 | 8 | 8.25 | 0.50 |
| 57, 59, 60, 61, 63 | 63 | 9 | 8.60 | 0.50 |
| 84 | 84 | 12 | 9.65 | 0.50 |
| 85, 90, 91 | 91 | 13 | 10.00 | 0.50 |
| 175 | 175 | 25 | 14.20 | 0.50 |
| 176, 180, 182 | 182 | 26 | 14.55 | 0.50 |

The overhead is `blockGen x inc` while `immutablePerfDays <= days`, and
`(immutablePerfDays + blockGen - days) x inc` when the lock is longer than
`days` (28/30 gives 12 increments, 29/30 gives 11, 42/45 gives 13, 56/60 gives
14, 84/90 gives 16, 175/180 gives 15). It is computed from `days`, not from the
point count. This is what makes the lock padding below work.

## Request fields tried (`vm --tb 10 --days 30`, baseline 35 points, 7.20)

| Field | Result |
|---|---|
| `Blockcloning=false` | no change (35 points, 7.20) |
| `ObjectStorage=false` | 42 points, 12.30, overhead 0. One extra week, not fewer points |
| `Blockcloning=false` + `ObjectStorage=false` | 42 points, every weekly full 5.0 TiB, 37.05 |
| `useVDV=false`, `isCopy=true`, `calculatorMode=1`, `hyperVisor=1` | no change |
| `largeBlock=true` | 35 points, increments double (0.1), 9.40 |
| `productVersion=1` | HTTP 400 |
| `immutablePerf=false` | 35 points, 6.70, overhead 0 |
| `immutablePerfDays=28` | 35 points, flags move, overhead unchanged (0.50) |
| `retention.days=28` (top-level `days=30`) | no change |
| Unknown keys, sent together: `foreverForward`, `isForeverForward`, `ForeverForwardIncremental`, `backupMode`, `BackupMode`, `backupChainType`, `chainType`, `syntheticFull`, `SyntheticFull`, `syntheticFullEnabled`, `activeFull`, `activeFullEnabled`, `fullBackupDay`, `weeklyFull`, `fullBackupInterval`, `transform`, `retentionType`, `restorePoints`, `retentionPoints` | no change (accepted and ignored) |

The payload and response contain no full-backup, synthetic-full, active-full
or backup-mode field. The public web page is a Blazor WebAssembly app, so its
request model wasn't readable without decompiling it; that was not attempted.

## Lock padding: `days = 7 x floor(N/7)`, `immutablePerfDays = N`

Target = hand arithmetic from the calculator's per-point sizes, an N-point
chain plus its block-generation overhead: `5.0 + (N - 1) x 0.05 +
blockGen x 0.05`. "Native" sends `--days N --immut N`.

The match is an identity, not an independent confirmation. With `days` a
multiple of 7, the performance tier is `full + (days - 1) x inc`, and the
overhead rule above adds `(immut + blockGen - days) x inc`. Together they sum
to `full + (immut + blockGen - 1) x inc` whatever `days` is: the lock alone
sets the total, and the layout never changes.

| N | native points / vault_tb | mapped days | mapped points / vault_tb / overhead | target |
|---:|---|---:|---|---:|
| Azure (block gen 10) | | | | |
| 30 | 35 / 7.20 | 28 | 28 / 6.95 / 0.60 | 6.95 |
| 45 | 49 / 7.90 | 42 | 42 / 7.70 / 0.65 | 7.70 |
| 60 | 63 / 8.60 | 56 | 56 / 8.45 / 0.70 | 8.45 |
| 90 | 91 / 10.00 | 84 | 84 / 9.95 / 0.80 | 9.95 |
| 180 | 182 / 14.55 | 175 | 175 / 14.45 / 0.75 | 14.45 |
| AWS (block gen 30) | | | | |
| 30 | 35 / 8.20 | 28 | 28 / 7.95 / 1.60 | 7.95 |
| 45 | 49 / 8.90 | 42 | 42 / 8.70 / 1.65 | 8.70 |
| 60 | 63 / 9.60 | 56 | 56 / 9.45 / 1.70 | 9.45 |
| 90 | 91 / 11.00 | 84 | 84 / 10.95 / 1.80 | 10.95 |
| 180 | 182 / 15.55 | 175 | 175 / 15.45 / 1.75 | 15.45 |

At `--change 3 --platform aws` (inc 0.15): N=45 native 16.70 (49 points),
mapped (42/45) 16.10, target 16.10. N=60 with a user lock of 30: native
(`--days 60 --immut 30`) 18.80, mapped (56/60) 18.35, target 18.35, but the
overhead reads 5.10 instead of 4.50.

What breaks:

- **Points and overhead are wrong.** 28 points for a 30-day policy, and
  `immut_overhead_tb` absorbs the missing increments. Even the oldest full is
  flagged immutable.
- **It sends `days` below the lock and below 30**, both of which the CLI's
  Vault rules reject (`days>=30` and `days>=immut`); the API accepts them
  silently.
- **GFS (4W/12M/1Y) no longer matches.** N=30: native 46 points, 9.95;
  mapped (28/30) 40 points, 9.85. Removing 5 dailies from native gives 9.70.
  The 46 to 40 drop is the six dailies D29–D34. M1 is a separate point both
  ways, but at `days=28` W4 grows from 0.05 to 0.15, and M1's `isGFS` flips
  from false to true (W1–W4 carry no `isGFS` either way). N=45: native 10.65, mapped (42/45) 10.45.
  Monthly-only GFS (`--months 12`) behaves the same: 9.95 against 9.85.
- **Vault Archive is unaffected but the performance tier still drifts.** With
  4W/12M/1Y `--archive`, `archive_tb` is 7.25 both ways; `--standalone` gives
  50.0 both ways. The performance total is 7.45 native against 7.35 mapped,
  with the same W4/M1 shift as above.
- Not checked: PUT figures under the mapping, `--copy` targets,
  `--forecast-years` capping and SOBR splits.

## Conclusion

No input we control makes `/VmAgent` lay out exactly N daily points for N in
30/45/60/90/180. The count is always rounded up to whole weeks, and no request
field (including `Blockcloning`, `ObjectStorage` and every guessed chain-mode
key) changes that. The closest is the lock padding above. It reproduces the
calculator's own N-point `vault_tb` on GFS-free policies for both block
generations, but only by misstating the point list and the immutability
overhead, sending values that break the Vault rules, and drifting once any
GFS is set.

Related, unverified for primary jobs: the official VBR docs say that for a
backup copy job, after GFS retention is enabled, the chain switches from
forever-forward incremental to forward incremental
([Long-Term Retention Policy (GFS)](https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_gfs.html),
confirmed on helpcenter.veeam.com, v13). The calculator's weekly GFS points sit
on its weekly synthetic fulls. The rule for primary backup jobs, and the
pre-13.2 docs, were not checked in this spike.

## Requests used

Scratch harness over `tools/probe.py`'s `requests_for` and `send`; each case
is reproducible with the CLI tool directly, for example:

```bash
python3 plugin/skills/vdc-vault-calc/scripts/vcalc.py vm --tb 10 --days 30 --points
python3 tools/probe.py --set days=28 --pick totalStorageTB --pick performanceTierImmutabilityTaxGB -- vm --tb 10 --days 30
python3 tools/probe.py --set ObjectStorage=false --pick totalStorageTB -- vm --tb 10 --days 30
python3 tools/probe.py --set days=42 --pick totalStorageTB -- vm --tb 10 --days 45 --immut 45 --platform aws
python3 tools/probe.py --set days=28 --pick totalStorageTB --pick disk:4 -- vm --tb 10 --days 30 --weeks 4 --months 12 --years 1 --archive
```

The unknown-key test added the keys to the payload directly, because
`probe.py --set` only overrides keys that already exist. About 90 requests in
all, sent one at a time.
