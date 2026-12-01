# Native copy endpoints vs independent re-runs

Question (#4): do the calculator's native copy models give different Vault figures from an independent re-run of the source workload with the copy's policy?

Observed against the live public API, `https://calculator.veeam.com/vse/api`, on 2026-12-02 (`GET /ServerVersion` returned `1.0.0.0`). All inputs are synthetic. Units are TiB, as everywhere in this repo.

## Answer

- **VM/Agent: there's nothing to compare.** `POST /CopyJob` returns HTTP 404 on the public API, and `/CopyJob` isn't listed in the public `swagger/v1/swagger.json` paths. `/VmAgent` has no hidden copy mode either. See [VM/Agent](#vmagent).
- **NAS/Object: no drift when the copy uses the same platform as the primary.** `secondaryCopies[]` on `/Unstructured` gives exactly the same figures as an independent `/Unstructured` run with the copy's policy in all 10 cases. That covers final capacity, month-1 capacity, and month-1 and final PUTs. The difference is 0.00 every time.
- **The native model is less expressive and less safe.** It sets block generation once for the whole request, it applies no Vault minimums, and the copy has to share the source's `sourceData`. In a mixed-platform case, the native figure is about 4.9% low or 5.2% high. See [Where native is worse](#where-native-is-worse).

**Recommendation:** don't use a native endpoint for Vault copies. Size each copy target with its own independent run (`vcalc.py vm` / `vcalc.py nas` with the copy's policy and platform). For NAS that gives the same numbers, with per-target platform and the CLI's Vault validation. Rerun the VM comparison once `/CopyJob` appears in the public swagger paths.

## NAS/Object: `secondaryCopies[]` vs a second run

Method:
- The primary is `vcalc.py nas --tb 50`, with the default policy of 30 days and 30-day immutability on Azure, unless the case says otherwise.
- The native run is the primary payload plus one `secondaryCopies[]` entry carrying the copy policy. It reads `secondaryRepos[0]`.
- The independent run is `vcalc.py nas --tb 50 <copy policy>`. It reads `primaryRepo`.

| Case (copy policy, platform) | Native final | Independent final | Diff | Native M1 | Independent M1 | PUTs/mo M1 / final (both) |
|---|---:|---:|---:|---:|---:|---|
| Short-term 30d, immut 30 (Azure) | 60.75 | 60.75 | 0.00 | 54.00 | 54.00 | 910 / 2504 |
| Short-term 60d, immut 30 (Azure) | 67.50 | 67.50 | 0.00 | 54.00 | 54.00 | 910 / 2504 |
| GFS 30d + 4w/12m/3y (Azure) | 87.08 | 87.08 | 0.00 | 80.33 | 80.33 | 910 / 2504 |
| Immutable 90d, immut 90 (Azure) | 87.75 | 87.75 | 0.00 | 54.00 | 54.00 | 910 / 2504 |
| Short-term 30d, immut 30 (AWS) | 65.25 | 65.25 | 0.00 | 58.50 | 58.50 | 910 / 914 |
| GFS 30d + 4w/12m/3y (AWS) | 91.58 | 91.58 | 0.00 | 84.83 | 84.83 | 910 / 914 |
| Immutable 90d, immut 90 (AWS) | 92.25 | 92.25 | 0.00 | 58.50 | 58.50 | 910 / 914 |
| GFS + 10% growth over 3y (Azure)¹ | 115.90 | 115.90 | 0.00 | 106.91 | 106.91 | 1211 / 3333 |
| GFS copy, primary also GFS (Azure) | 87.08 | 87.08 | 0.00 | 80.33 | 80.33 | 910 / 2504 |
| Short-term copy, primary 90d immut 90 (Azure) | 60.75 | 60.75 | 0.00 | 54.00 | 54.00 | 910 / 2504 |

¹ In this case the growth is in the shared `sourceData`, so the primary has it too.

The last two rows show that the secondary figure doesn't depend on the primary's retention. A secondary is sized as if it were its own primary with the copy's retention and immutability. Running several secondaries in one request (`[GFS 4w/12m/3y, 90d short-term]` → `[87.08, 74.25]`) also gives the same figures as separate runs.

### Where native is worse

1. **Block generation is set once for the whole request.** `blockGenerationDays` is a top-level field, and it applies to the primary and to every secondary.
   - Azure primary (10) with an AWS-style copy: the native secondary is **87.08**, but an independent AWS run is **91.58**. Native is 4.9% low.
   - AWS primary (30) with an Azure-style copy: the native secondary is **91.58**, but an independent Azure run is **87.08**. Native is 5.2% high.
   - Adding `blockGenerationDays: 30` inside a `secondaryCopies[]` entry is silently ignored. The result was still 87.08 and the request wasn't rejected, so a per-copy platform can't be expressed natively.
2. **No Vault minimums.** A secondary with 7 days of retention and 7 days of immutability was accepted and sized at 50.40. The API only checks its own range limits. It doesn't check Vault's 30-day immutability minimum or VBR's rules, so these have to stay client-side either way.
3. **Shared source.** `sourceData` (size, items, change, reduction, growth) is shared, so a copy that protects only part of the source, or that uses a different growth assumption, can't be sized natively.
4. **No Vault Archive.** NAS secondaries are object or disk repositories. Like `archiveCopy`, they aren't Vault Archive.

The only thing native has going for it is one HTTP call in place of N+1. It doesn't change any figure.

## VM/Agent

- `POST /CopyJob` with the expected camelCase body (below) returned **HTTP 404** with an empty body. Lowercase variants also returned 404.
- The public swagger lists these paths, and none of them is a copy endpoint: `/BackupServer, /Cdp, /Db, /EntraId, /FileToTape, /Kasten, /Mongo, /One, /PublicCloud, /Securiti, /ServerVersion, /Tape, /Unstructured, /VB365, /Vbsf, /VmAgent, /VmReplication`.
- `isCopy` isn't in the public `VmAgentInputs` schema. Setting it to `true` on `/VmAgent` changed nothing:
  - The 50 TiB GFS case gave `totalStorageTB` 58.75 both ways.
  - The 50 TiB short-term case gave 36 both ways.

Even if `/CopyJob` ships, the expected request has no Vault flags (`useVDV`, `isCapTierVDCV`), no archive tier and no PUT output, so `/VmAgent` would still be needed for anything except the performance-tier total.

Baselines for the independent route are below, for when `/CopyJob` can be compared. They use `vcalc.py vm --tb 50 <policy>` with default change 1% and reduction 50%.

| Copy policy | Azure (10) vault_tb | AWS (30) vault_tb | Native `/CopyJob` |
|---|---:|---:|---|
| Short-term 30d, immut 30 | 36.0 | 41.0 | n/a (404) |
| GFS 30d + 4w/12m/3y | 58.8 | 63.8 | n/a (404) |
| Immutable 90d, immut 90 | 50.0 | 55.0 | n/a (404) |

## Payloads used

Independent NAS run for the GFS case, from `vcalc.py nas --tb 50 --weeks 4 --months 12 --years 3 --dry-run`:

```json
{"calculatorMode":1,"blockGenerationDays":10,"useNativeCft":false,
 "sourceData":{"sourceType":0,"sourceDataTB":50.0,"itemsCountM":50,"sourcesCount":1,"dataReductionPct":10,"dailyChangeRatePct":0.5,"yoYGrowthPct":0,"projectionYears":0},
 "primaryCopy":{"repo":{"repoMedia":1,"immutability":true,"immutabilityDays":30},"retentionDays":30,"retentionWeeks":4,"retentionMonths":12,"retentionYears":3,"incBackupWindowHours":8},
 "archiveCopy":{"copyToArchive":false}}
```

Native NAS run for the same case: the default primary plus one secondary.

```json
{"calculatorMode":1,"blockGenerationDays":10,"useNativeCft":false,
 "sourceData":{"sourceType":0,"sourceDataTB":50.0,"itemsCountM":50,"sourcesCount":1,"dataReductionPct":10,"dailyChangeRatePct":0.5,"yoYGrowthPct":0,"projectionYears":0},
 "primaryCopy":{"repo":{"repoMedia":1,"immutability":true,"immutabilityDays":30},"retentionDays":30,"retentionWeeks":0,"retentionMonths":0,"retentionYears":0,"incBackupWindowHours":8},
 "archiveCopy":{"copyToArchive":false},
 "secondaryCopies":[{"repo":{"repoMedia":1,"immutability":true,"immutabilityDays":30},"retentionDays":30,"retentionWeeks":4,"retentionMonths":12,"retentionYears":3,"incBackupWindowHours":8}]}
```

The other cases differ only as follows:
- Retention and immutability go into `secondaryCopies[0]` (native) and `primaryCopy` (independent).
- AWS is `blockGenerationDays: 30`.
- Growth is `yoYGrowthPct: 10, projectionYears: 3`.

Results come from:
- `secondaryRepos[i].objectCapacityTB.objCapacityFinalTB` / `objCapacityMonth1TB` and `objPuts.objPutsMonth1` / `objPutsFinal` for native runs.
- `primaryRepo.*` for independent runs.

Attempted `/CopyJob` body (404):

```json
{"sourceTB":50,"changeRate":1,"reduction":50,"growthFactor":0,"projectLength":0,"days":30,
 "weeklies":4,"monthlies":12,"yearlies":3,"copyMode":0,"objectStorage":true,"blockCloning":true,
 "immutable":true,"immutableDays":30,"objectProvider":0,"blockGenerationDays":10}
```

VM independent runs use the payload from `vcalc.py vm --tb 50 <policy> --dry-run`.

## Implications for #6 (copy job CLI shape)

- Size each copy with an independent run per target. Native NAS secondaries give nothing a re-run doesn't, and they lose per-target platform.
- Platform (block generation) has to be a per-copy setting. It can't be inherited silently from the source.
- The Vault rules have to be checked on the client for each target, because the API enforces none of them for secondaries.
- A copy inherits only the source size, change, reduction and growth. Retention, immutability and platform belong to each target.
