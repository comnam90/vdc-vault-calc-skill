# How does /PublicCloud size `Db*` for Azure and AWS?

Ticket: #100 (child of map #97). Measured 2026-12-09 against the live public API, `https://calculator.veeam.com/vse/api`.

## Answer

All findings are the **calculator's** behaviour, measured. No VB for Azure / VB for AWS docs were consulted: whether the plug-ins can send DB backups to Vault at all is a separate ticket.

- **The figure is `data.dbCapacityTb`.** It holds the DB **object tier** only, with growth applied. The snapshot tier is reported separately in `dbMonthlyCapacityTb*Snap` and is never added to `dbCapacityTb`.
- **Azure (`Type` 0) DB = `/PublicCloud` VM, figure for figure.** Every case where both were sent agreed: 6.7, 7.2 and 9.95 TB. CompressionPercent applies, and immutability adds 10 days of block generation.
- **AWS (`Type` 1) DB = exactly 2x the Azure DB at CompressionPercent 50.** On AWS, CompressionPercent is ignored for DB (0 and 50 both give 13.4). Immutability still adds **10** days of block generation. That differs from the AWS VM figure, which is compressed and uses 25 days.
- **Against `/VmAgent` (Vault, `blockGenerationDays` 10, Reduction = CompressionPercent):**
  - The Azure DB matches on daily-only, immutability-window and yearly-GFS cases (7.2, 10.2, 6.15, 8.1).
  - It doesn't match with 12 monthlies: `/PublicCloud` gives 9.95 for both DB and VM, `/VmAgent` gives 10.0.
  - The AWS DB (14.4 with immutability) equals `/VmAgent` at Reduction **0** and block generation **10**, measured. That is the Azure-edition setting, not the 30 that `vm --platform aws` sends.
- **DB and VM inputs are independent** in one request. Adding `Vm*` doesn't change any `db*` field, and adding `Db*` doesn't change the VM figure.
- **The monthly DB fields agree with the main figure on both platforms.** `dbMonthlyCapacityTbProjectedObject` = `dbCapacityTb`, and `...InitialObject` is the same figure before growth. This held with immutability, GFS and growth on AWS. The VM fields, by contrast, are wrong for AWS: 7.95 vs 7.2.
- **Silently accepted:** misspelled keys (dropped), case-variant keys (accepted, because binding is case-insensitive), a change of 0 (read as 1%), a change below 0.1% (shrinks the whole result) and a negative change (negative capacity, HTTP 200).

## The fitted sizing rule (calculator, Azure DB)

S = `DbSourceTb`, c = `DbChangeRatePercent`/100, r = `CompressionPercent`/100 (Azure; AWS uses r = 0), d = `DbObjectRetention.Days`.

```
dbCapacityTb = (1 - r) * S * [ 1 + c * (7*ceil(d/7) - 1)          # one full + whole-week daily points
                               + c * (3*W' + 5*M' + 18*Y)          # GFS points beyond the daily window
                               + c * max(0, I + 10 - d) ]          # immutability, only when Immutability=true
               * (1 + g)^years                                     # GrowthRatePercent over GrowthRateScopeYears
```

- W' is the weeklies beyond the daily window's weeks (W − ceil(d/7)), M' is the monthlies beyond the first, Y is the yearlies.
- I is `DbImmutabilityDays`; I = 0 behaves like I = d.
- The rule fits every measurement below with a change of 0.1% or more. It is a fit, not a documented formula.
- It doesn't fit change 0, 0.05 or -1 (see the first table).
- The GFS terms were measured at Days 30 only. At Days 30, "monthlies beyond the first" and "monthlies beyond the daily window" are the same thing, so the data can't tell which one M' means.
- The GFS per-point weights (3, 5 and 18 days of change) come from one or two points each.

## Evidence

**Base request:** every row below is this request with the listed overrides. Figures are `dbCapacityTb` unless marked otherwise. Obj and snap are `dbMonthlyCapacityTbInitial{Object,Snap}`.

```json
{"Type":0,"DbSourceTb":10.0,"DbChangeRatePercent":1,"CompressionPercent":50,
 "DbObjectRetention":{"Days":30,"Gfs":{"Weeks":0,"Months":0,"Years":0}},
 "DbSnapRetention":{"Days":0,"Gfs":{"Weeks":0,"Months":0,"Years":0}},
 "Immutability":false,"DbImmutabilityDays":0,"GrowthRatePercent":0,"GrowthRateScopeYears":0}
```

### Retention, change, compression (Azure)

| Overrides | dbCapacityTb | Note |
|---|---|---|
| none | 6.7 | 5 full + 34 x 0.05 |
| `DbObjectRetention.Days` 1 | 5.3 | |
| Days 7 | 5.3 | 1–7 days, same figure |
| Days 8 | 5.65 | |
| Days 10 | 5.65 | |
| Days 14 | 5.65 | 8–14 days, same figure |
| Days 60 | 8.1 | 62 points |
| Days 90 | 9.5 | 90 points |
| `DbChangeRatePercent` 2 | 8.4 | incremental part doubles |
| `CompressionPercent` 0 | 13.4 | whole figure doubles |
| change 0.1 | 5.17 | |
| change 0 | 6.7 | capacity reads as 1%, but `dbApiCalls` doesn't (10486 vs 45718 at 1%) |
| change 0.05 | 2.585 | below the 5 TB full: shrinks the whole result |
| change -1 | -51.7 | HTTP 200, `dbApiCalls` -24746 |

### GFS on `DbObjectRetention` (Azure, Days 30)

| Overrides | dbCapacityTb |
|---|---|
| `Gfs.Weeks` 4 | 6.7 (no change) |
| Weeks 8 | 7.15 |
| `Gfs.Months` 2 | 6.95 |
| Months 6 | 7.95 |
| Months 12 | 9.45 |
| `Gfs.Years` 1 | 7.6 |
| Years 3 | 9.4 |
| change 2, Months 12 | 13.9 (GFS increment doubles: 5.5 vs 2.75) |
| change 2, Years 1 | 10.2 (1.8 vs 0.9) |

### Restore-point counts and the snapshot tier (Azure unless noted)

| Overrides | dbCapacityTb | obj / snap |
|---|---|---|
| `DbSnapRetention.Days` 7 | 6.7 | 6.7 / 5.3 |
| `Type` 1, `DbSnapRetention.Days` 7 | 13.4 | 13.4 / 10.6 |
| `DbRestorePointsObject` 30 | 6.7 | 6.7 / 0 |
| `DbRestorePointsObject` 30, `DbRestorePointsSnap` 7 | 6.7 | 6.7 / 5.3 |
| `DbRestorePointsObject` 10, `Gfs.Months` 12 | 5.65 | replaces Days *and* GFS |

### Immutability

| Overrides | dbCapacityTb | snap |
|---|---|---|
| `Immutability` true | 7.2 | 0.5 |
| Immutability, `DbImmutabilityDays` 30 | 7.2 | 2 |
| Immutability, `DbRestorePoints` 30 | 7.2 | 2 |
| Immutability, `DbImmutabilityDays` 90 | 10.2 | 5 |
| Immutability, ImmutabilityDays 90, `DbSnapRetention.Days` 7 | 10.2 | 9.95 |
| Immutability, `DbObjectRetention.Days` 10 | 6.15 | 0.5 |
| Immutability, `Gfs.Months` 12 | 9.95 | 0.5 |
| Immutability, `Gfs.Years` 1 | 8.1 | 0.5 |
| `Type` 1, Immutability | 14.4 | 1 |
| `Type` 1, Immutability, ImmutabilityDays 90 | 20.4 | 10 |

- **Object tier:** immutability adds (I + 10 − d) days of change, so 10 days at I ≤ d. This is the same on AWS: +1.0 TB uncompressed, which is 10 days, not 25 or 30.
- **The snapshot fields** carry an immutability term even when the snapshot tier has no retention (0.5 at `DbSnapRetention.Days` 0). `DbRestorePoints` moves only that snapshot figure: object 7.2 either way, snap 0.5 → 2. That matches the schema description, which says `DbRestorePoints` "only affects the immutability retention window".

### AWS vs Azure

| Overrides | dbCapacityTb |
|---|---|
| `Type` 1 | 13.4 |
| `Type` 1, `CompressionPercent` 0 | 13.4 |
| `Type` 1, Days 10 | 11.3 |
| `Type` 1, Months 12 | 18.9 |

Each figure is exactly 2x its Azure counterpart (6.7, 5.65, 9.45).

### Growth and the monthly fields

| Overrides | dbCapacityTb | InitialObject | ProjectedObject |
|---|---|---|---|
| `GrowthRatePercent` 10, `GrowthRateScopeYears` 3 | 8.9177 | 6.7 | 8.9177 (= 6.7 x 1.1³) |
| `Type` 1, growth 10/3, Immutability, Months 12 | 26.4869 | 19.9 | 26.4869 (snap 1 → 1.331) |

### DB and VM in one request

Each request adds `VmSourceTb` 10, `VmChangeRatePercent` 1, `VmObjectRetention` {Days 30, GFS as listed}, and `VmImmutabilityDays` (0, or 30 with Immutability).

| Request | dbCapacityTb | `vmResults.objectRes.capacityTB` / `monthlyCapacityTbInitial` |
|---|---|---|
| Azure, DB + VM | 6.7 | 6.7 / 6.7 |
| Azure, VM only (`DbSourceTb` 0) | 0 | 6.7 |
| Azure, Immutability, DB and VM Months 12 | 9.95 | 9.95 |
| AWS, DB + VM | 13.4 | 6.7 / 6.7 |
| AWS, Immutability, VM ImmutabilityDays 30 | 14.4 | 7.95 / 7.2 |

The DB figures equal the DB-only requests above (6.7, 9.95, 13.4, 14.4). On AWS the VM object tier is compressed (6.7) but the DB isn't (13.4). The VM's immutability overhead is 25 days (7.95 − 6.7 = 1.25), and its monthly field shows 10 days (7.2).

### Against /VmAgent (Vault, Azure block generation 10)

| `vcalc.py vm` (or `tools/probe.py`) | `/VmAgent` vault_tb | Azure DB, Immutability |
|---|---|---|
| `vm --tb 10 --days 30 --platform azure` | 7.2 | 7.2 |
| same `--years 1` | 8.1 | 8.1 |
| same `--months 12` | **10.0** | **9.95** |
| probe `--set Reduction=0 -- vm --tb 10 --days 30 --platform azure` | 14.4 | AWS DB, Immutability: 14.4 |
| probe `--set immutablePerfDays=90 --set immutableCapDays=90 -- vm --tb 10 --days 30` | 10.2 | 10.2 (ImmutabilityDays 90) |
| probe `--set retention.days=10 --set days=10 --set immutablePerfDays=10 --set immutableCapDays=10 -- vm --tb 10 --days 30` | 6.15 | 6.15 (Days 10) |

### What the API accepts silently

| Overrides | dbCapacityTb | Reading |
|---|---|---|
| Immutability, `DbImmutablityDays` 90 (typo, `DbImmutabilityDays` removed) | 7.2 | typo dropped, so the window is derived |
| `dbsourcetb` 20 (lowercase, `DbSourceTb` removed) | 13.4 | accepted: binding is case-insensitive |
| change 0, 0.05 and -1 | see the first table | no validation |

### Public API schema

The public OpenAPI document at `https://calculator.veeam.com/vse/api/swagger/v1/swagger.json` (schema `PublicCloudInputs`) describes the same fields. It is consistent with the measurements on these points:
- `DbRestorePointsObject` "replaces `DbObjectRetention` for capacity sizing" when it is non-zero.
- `CompressionPercent` "Applies to Azure DB backups and to VM object-tier backups on Azure and AWS".
- `dbCapacityTb` is the total DB capacity "including compression (where applicable), growth projection, and any immutability overhead".

## Still open

- **Why 12 monthlies differ by 0.05 TB** between `/PublicCloud` (9.95) and `/VmAgent` (10.0). The weekly-GFS comparison wasn't measured against `/VmAgent`.
- **The GFS weights** of 3, 5 and 18 days of change per weekly, monthly and yearly point beyond the daily window are fitted from few points. Weeklies combined with monthlies weren't tested.
- **Whether the Azure snapshot tier reads `CompressionPercent` or a fixed 50%.** The schema says snapshot tiers use a fixed reduction, and 5.3 at 7 days fits either reading. Snapshot storage is out of scope for the map.
- **Whether VB for Azure / VB for AWS write DB backups to Vault (or any object repository) in a way this model reflects** is a product question for the docs ticket, not measured here.
