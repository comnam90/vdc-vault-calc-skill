# Vault figures from `/PublicCloud` for Azure VM and AWS EC2 backups

Answers issue #2. Every figure below was observed against the live public API
(`POST https://calculator.veeam.com/vse/api/PublicCloud` and `/VmAgent`) on
2026-12-02. All inputs are synthetic. Block generation behaviour is confirmed
against the official Veeam docs linked inline.

## Short answer

- **The Vault figure is `data.vmResults.objectRes.capacityTB`.** The response
  is camelCase and wrapped in `{success, data}`, even though the request is
  PascalCase.
- **Block generation is 10 days for Azure (`Type: 0`) and 25 days for AWS
  (`Type: 1`).** These are the backup appliances' own documented generation
  periods. The Vault tab uses 10 or 30, which is VBR's value for its own
  object repositories.
- **`/PublicCloud` object capacity equals `/VmAgent` `totalStorageTB` exactly.**
  That holds for the Vault payload `vcalc.py vm --dry-run` builds, as long as
  `blockGenerationDays` is the provider's value (10 or 25). It held for every
  case tested. Azure doesn't drift at all. AWS comes out 1.7% to 6% lower than
  `vcalc.py vm --platform aws`, entirely because of 25 vs 30 days of block
  generation.
- **The server validates nothing.** Misspelled keys are dropped silently and
  defaults fill in. All Vault rules must be enforced on the client.

## Minimal payload (VM only)

```json
{
  "Type": 0,
  "VmSourceTb": 10,
  "VmChangeRatePercent": 1,
  "VmObjectRetention": { "Days": 30, "Gfs": { "Weeks": 4, "Months": 12, "Years": 1 } },
  "Immutability": true,
  "VmImmutabilityDays": 30
}
```

Response, trimmed to the object tier:

```json
{"success": true, "data": {"vmResults": {"objectRes": {
  "capacityTB": 9.95, "apiCalls": 346031,
  "monthlyCapacityTbInitial": 9.95, "monthlyCapacityTbProjected": 9.95 }}}}
```

Optional fields: `CompressionPercent` defaults to 50. `GrowthRatePercent` and
`GrowthRateScopeYears` default to 0. `VmSnapRetention` is an object shaped
like `VmObjectRetention` and only affects `snapResults`, which is out of scope.

What a payload needs to produce a non-zero figure:

| Payload | capacityTB |
|---|---|
| `{}` | 0 (still HTTP 200) |
| `{"Type":0,"VmSourceTb":10}` | 0 (still HTTP 200) |
| `{"Type":0,"VmSourceTb":10,"VmObjectRetention":{"Days":30}}` | 6.7 |
| `VmObjectRetention.Days: 0` | 0 |

So the minimum is `VmSourceTb` plus `VmObjectRetention.Days`. If `Gfs` is
missing, the result is no GFS. If `Type` is missing, Azure is assumed. Any
unknown `Type` integer (tested 2 and 99) is accepted. Type 99 behaved like
Azure, and type 2 gave a different figure (4.69 in a no-immutability case).

## Which field is the Vault figure

`data.vmResults.objectRes.capacityTB` is the backup (object) tier including
the immutability overhead. It's the only field that matches `/VmAgent`
`totalStorageTB`, the field the existing `vm` command reports as `vault_tb`.

Don't use `monthlyCapacityTbInitial` or `monthlyCapacityTbProjected`. They match
`capacityTB` for Azure. For AWS they are lower and equal the Azure figure, so
they don't apply the 25-day generation:

| Case (10 TiB, change 1%, immutability 30 days) | AWS capacityTB | AWS monthlyCapacityTbProjected |
|---|---|---|
| 30 days, GFS 4/12/1 | 10.7 | 9.95 |
| 30 days, no GFS | 7.95 | 7.2 |

`snapResults` is snapshot storage, which the map puts out of scope.
`apiCalls` is a different kind of count from the `/VmAgent` PUT figures, so it
isn't compared here.

## Block generation per provider

Immutability extends each block's lifetime by one block generation period.
The observed increase is exactly one generation's worth of daily increments.
The examples are 10 TiB, change 5%, compression 50%, 30 days, no GFS, so one
daily increment is 0.25:

| Type | Immutability off | Immutability 30 days | Increase | Days of increments |
|---|---|---|---|---|
| 0 (Azure) | 13.5 | 16.0 | 2.5 | 10 |
| 1 (AWS) | 13.5 | 19.75 | 6.25 | 25 |

The official docs match this:
- [VB for Azure, Block Generation](https://helpcenter.veeam.com/docs/vbr/userguide/azure_block_generation.html)
  describes a generation as a period of up to 10 days.
- [VB for AWS, Block Generation](https://helpcenter.veeam.com/docs/vbr/userguide/aws_block_generation.html)
  describes a period of up to 25 days, during which blocks share one
  immutability expiry.
- For comparison, [VBR performance tier block generation](https://helpcenter.veeam.com/docs/vbr/userguide/performance_tier_block_generation.html)
  adds 30 days for Amazon S3 and 10 days for other object storage. That's
  where the Vault tab's 10 and 30 come from. The difference is that a backup
  appliance writes the data in one case and VBR writes it in the other.

Block generation can't be overridden. `blockGenerationDays` in a
`/PublicCloud` body is ignored (tested with 30).

## How `Immutability` and `VmImmutabilityDays` change the result

All cases are 10 TiB, change 1%, compression 50%, no GFS.

| Days | Immutability | VmImmutabilityDays | Azure | AWS |
|---|---|---|---|---|
| 30 | false | any (tested 90) | 6.7 | 6.7 |
| 30 | true | 1, 10, 20 or 30 | 7.2 | 7.95 |
| 30 | true | 45 | 7.95 | 8.7 |
| 30 | true | 60 | 8.7 | 9.45 |
| 30 | true | 90 | 10.2 | 10.95 |
| 60 | false | n/a | 8.1 | 8.1 |
| 60 | true | 30 | 8.6 | 9.35 |
| 60 | true | 90 | 10.1 | 10.85 |

- **`Immutability: false`** turns off the overhead and ignores
  `VmImmutabilityDays`. With immutability off, Azure and AWS give identical
  figures, so the provider matters only through block generation.
- **`Immutability: true`** adds one block generation (10 or 25 days of
  increments).
- **When `VmImmutabilityDays` ≤ `Days`, capacity doesn't change.** When it's
  higher, each extra day adds one daily increment. That's the same as
  extending retention to the immutability period.
- **A `VmImmutabilityDays` of 0, or leaving it out, falls back to `Days`.**
  This doesn't change the object figure.
- **Values below Vault's 30-day minimum are accepted** (tested 1 day). Values
  above `Days` are accepted too.

## Growth and compression

- **Compression.** Capacity scales with `(100 − CompressionPercent) / 100`.
  With 10 TiB, change 1% and GFS 4/12/1, compression 0 gives 19.9, 50 or
  omitted gives 9.95, and 60 gives 7.96. An explicit 0 means no compression.
  Only omitting the field gives the default of 50.
- **Growth** compounds yearly over `GrowthRateScopeYears`. 10% over 3 years
  gives 13.243 = 9.95 × 1.1³. If `GrowthRateScopeYears` is 0, growth has no
  effect (9.95).
- **Change rate** is linear from 1% upward. At 10 TiB, 30 days, no GFS and no
  immutability, each percentage point adds 1.7 (6.7, 8.4, 13.5 and 22.0 at 1,
  2, 5 and 10%). **A change rate of 0% gives the same figure as 1%** (6.7 vs
  6.7), and so does leaving the field out.
- **Retention days are not linear in increments** (14 days gives 13
  increments, 30 gives 34, 60 gives 62, 90 gives 90 and 120 gives 125). This
  is the same restore-point model `/VmAgent` uses, as the exact match below
  shows.

## Units and proportionality

Capacity is proportional to `VmSourceTb`. At GFS 4/12/1 with immutability 30,
sources of 10, 20 and 100 give 9.95, 19.9 and 99.5. The API applies no
TB↔TiB conversion: a full backup is exactly `source × (1 − compression)`. The
result is in whatever unit the input is in.

`/PublicCloud` matches `/VmAgent` exactly (see below), so it has the same
binary-TiB semantics `vcalc.py` already documents. This is an inference from
that match, not a separate measurement. A `cloud` command should take `--tb`
in TiB and convert `--source-unit tb` the same way `vm` does.

## Drift against `/VmAgent` (Vault flags, same policy)

For each case, the `/VmAgent` payload came from
`vcalc.py vm ... --dry-run` with only `blockGenerationDays` changed. It was
posted raw, and `totalStorageTB` was compared unrounded. Every case used
compression 50% and immutability equal to `Days`.

| Source TiB | Change | Days | GFS w/m/y | Growth | `/PublicCloud` Azure | `/VmAgent` bg 10 | `/PublicCloud` AWS | `/VmAgent` bg 25 | `/VmAgent` bg 30 (`--platform aws`) | AWS drift vs bg 30 |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 | 1% | 30 | 4/12/1 | 0 | 9.95 | 9.95 | 10.7 | 10.7 | 10.95 | −0.25 (−2.3%) |
| 10 | 5% | 30 | 0/0/0 | 0 | 16.0 | 16.0 | 19.75 | 19.75 | 21.0 | −1.25 (−6.0%) |
| 10 | 1% | 30 | 4/12/1 | 10%/3y | 13.243 | 13.243 | 14.242 | 14.242 | 14.574 | −0.332 (−2.3%) |
| 31.9 | 3% | 30 | 5/12/3 | 0 | 80.547 | 80.547 | 87.725 | 87.725 | 90.117 | −2.392 (−2.7%) |
| 100 | 2% | 60 | 4/12/7 | 0 | 280.0 | 280.0 | 295.0 | 295.0 | 300.0 | −5.0 (−1.7%) |
| 10 | 5% | 30 | 4/12/1 | 0 | 29.75 | 29.75 | 33.5 | 33.5 | 34.75 | −1.25 (−3.6%) |

The results:
- **Azure has zero drift.** `/PublicCloud` Azure equals `/VmAgent` with the
  Vault flags and block generation 10.
- **AWS equals `/VmAgent` with block generation 25.**
- **The AWS drift against the current `vm --platform aws` is only the 5-day
  difference in block generation.** It is 5 days of increments on top of the
  immutability overhead, so it grows with change rate and source size and is
  independent of GFS.

`/VmAgent` payload used, from `vcalc.py vm --tb 10 --change 5 --dry-run`:

```json
{"sourceTB":10.0,"ChangeRate":5,"Reduction":50,"backupWindowHours":8,"GrowthRatePercent":0,
 "GrowthRateScopeYears":0,"blockGenerationDays":25,
 "retention":{"days":30,"isGfsDefined":true,"gfs":{"isDefined":true,"weeks":0,"months":0,"years":0}},
 "useVDV":true,"days":30,"Weeklies":0,"Monthlies":0,"Yearlies":0,"Blockcloning":true,"ObjectStorage":true,
 "moveCapacityTierEnabled":false,"capacityTierDays":35,"copyCapacityTierEnabled":false,
 "immutablePerf":true,"immutablePerfDays":30,"immutableCap":true,"immutableCapDays":30,
 "archiveTierEnabled":false,"archiveTierStandalone":false,"archiveTierDays":90,"isCapTierVDCV":true,
 "enableEntropyScanning":false,"preferPhysicalProxySizing":false,"largeBlock":false,
 "hyperVisor":0,"calculatorMode":0,"productVersion":0,"isCopy":false}
```

It returns `totalStorageTB` 19.75, which is identical to `/PublicCloud` with
`Type: 1` and the same policy.

## Field handling: ignored, tolerated and rejected

Base case: Azure, 10 TiB, change 5%, 30 days, GFS 4/12/1, immutability 30,
which gives 29.75.

**Key matching is case-insensitive.**

| Sent | Effect | capacityTB |
|---|---|---|
| All keys camelCase (`type`, `vmSourceTb`, `gfs`, `days`…) | Works | 29.75 |
| `VmSourceTB: 20` | Treated as `VmSourceTb` | 59.5 |
| `GFS` instead of `Gfs` | Works | 29.75 |
| `"VmSourceTb": "10"` (string) | Accepted as a number | 29.75 |

**Unknown or misspelled keys are dropped silently,** and defaults fill in.

| Sent | Effect | capacityTB |
|---|---|---|
| `VmSourceTiB: 20` instead of `VmSourceTb` | Source becomes 0 | 0 |
| `VmChangeRate: 10` instead of `VmChangeRatePercent` | Change rate defaults (same as 1%) | 9.95 |
| `Immutable: true` instead of `Immutability` | **Immutability is silently off** | 27.25 |
| `VmImmutibilityDays: 90` (typo) | Falls back to `Days` | 29.75 |
| `Compression: 0`, `Reduction: 0` | Ignored, compression stays 50 | 29.75 |
| `blockGenerationDays: 30` | Ignored | 29.75 |
| `useVDV`, `isCapTierVDCV` | Ignored | 29.75 |
| `VmObjectRetention` omitted | Not zero, an odd partial figure | 10.0 |

**Some values are rejected with HTTP 400:**
- a string `Type` (`"Azure"`)
- a string boolean (`"true"`)
- a fractional `Days` (30.5)
- an integer `VmSnapRetention`

**Some values are accepted that a client must reject:**
- a negative `VmSourceTb` (returns −232.5)
- immutability under 30 days
- `VmImmutabilityDays` greater than `Days`
- unknown `Type` values

## Notes for downstream tickets

These are checks for the tickets, not decisions.

- **#5 cloud command.**
  - `/VmAgent` with the Vault flags and `blockGenerationDays` 10 or 25
    reproduces `/PublicCloud` `objectRes.capacityTB` exactly. That means the
    `cloud` command could reuse the existing `vm` request with a
    cloud-specific block generation, and gain PUTs and `--points` for free.
    Calling `/PublicCloud` would gain only a second endpoint to maintain.
  - Either way, the client must enforce every rule: immutability ≥ 30, days
    ≥ immutability and source > 0. It must also always send exact
    PascalCase field names, because a misspelling silently changes the result
    rather than erroring. `Immutable` vs `Immutability` is the worst trap.
  - **Open question:** when VB for AWS writes to a Vault repository hosted on
    AWS, which block generation applies: the appliance's documented 25 days,
    or VBR's 30 days for Amazon S3? `/PublicCloud` assumes the appliance's
    25. The docs above describe 25 days for the appliance's own S3
    repositories, and they don't mention Vault.
- **#7 cloud BCJ.** A backup copy job into a Vault or Vault Archive SOBR is
  written by VBR, not by the appliance. VBR's own block generation (10 or 30)
  probably applies to the copy, not the appliance's 25. That ticket should
  check this. If it holds, the copy can be sized with the existing `vm`
  request and `--platform`.
