# Research: `/VmAgent` sizing of a hardened-repository SOBR with a Vault capacity tier and Vault Archive

Ticket: #23 (map #21). All figures were observed against the live public API
`POST https://calculator.veeam.com/vse/api/VmAgent` on 2026-12-02. Docs are Veeam Help Center, VBR 13 user guide.
I didn't check the figures in the web UI: the calculator now opens a multi-step Scenario Builder, and I didn't build a SOBR scenario in it. A follow-up should capture the UI's `/VmAgent` request for a SOBR, especially `immutableCapDays` (see finding 3).

## Summary

- **Request.** Take today's `build_vm` payload and change these fields:
  - `useVDV:false`, `ObjectStorage:false`, `Blockcloning:true` (XFS fast clone).
  - `copyCapacityTierEnabled` and/or `moveCapacityTierEnabled` set to true.
  - `immutableCap:true`, `immutableCapDays` = the **capacity tier's** immutability (Vault ≥ 30), not the archive's 180.
  - `capacityTierDays` = the move operational restore window.
  - `isCapTierVDCV:true`, because it switches on the API's Vault Archive validation.
- **Tiers.** Each tier is one `repoCompute.compute.volumes[]` entry:
  - `diskPurpose` **2**: the local block performance tier.
  - `diskPurpose` **13**: the Vault capacity tier, including its immutability overhead.
  - `diskPurpose` **4**: Vault Archive.
- **`totalStorageTB` is the local tier only.** It equals diskPurpose 2, so in a SOBR request `figures_vm` would mislabel it as `vault_tb`.
- **Immutability overhead lands on the capacity tier only** (`capacityTierImmutabilityTaxGB`), and it is daily increment × (`immutableCapDays` + `blockGenerationDays`).
  - This is not the formula the Vault-as-performance case uses, which is increment × block generation.
  - A hardened (block) performance tier has no overhead, and `immutablePerf`/`immutablePerfDays` change nothing.
- **Copy vs move.**
  - Copy leaves the local tier unchanged and puts a full copy in the capacity tier.
  - Move cuts the local tier to about `capacityTierDays` (minimum 14 points).
  - Both together: local as with move, capacity as with copy.
- **Vault Archive.** Archive works with copy-only, move-only and both, and gives the same `archive_tb` in each case. It needs a capacity tier: with a block performance tier and no capacity tier, the API returns archive 0 without an error.
- **Known gaps (VBR behaviour the API doesn't model).**
  - With move, VBR keeps a hardened repository's files local until their immutability expires.
  - With copy, VBR keeps local files while immutable copies of them exist in the capacity tier.
  - The API models neither, so with move its local figure can be too low.

## Base request used for every run

Source data and retention are those of the reference example: 31.9 TiB, 1% change, 50% reduction, 30 days, 5W/12M/3Y.
The block generation is 10 (Azure) unless a run says otherwise.
The payload differs from today's `vm --archive --dry-run` payload only in these fields:

```json
{"useVDV": false, "ObjectStorage": false, "Blockcloning": true,
 "immutablePerf": true, "immutablePerfDays": 30,
 "immutableCap": true, "immutableCapDays": 30,
 "capacityTierDays": 14, "isCapTierVDCV": true,
 "copyCapacityTierEnabled": false, "moveCapacityTierEnabled": false,
 "archiveTierEnabled": false, "archiveTierDays": 90, "archiveTierStandalone": false}
```

Each run below names the fields it changes from this base. The control is the same base with today's Vault flags (`useVDV:true, ObjectStorage:true, capacityTierDays:35, immutableCapDays:180, archiveTierEnabled:true`). It still gives `totalStorageTB` 23.766 and archive 28.869, the published 23.8 / 28.9.

## Findings by ticket bullet

### 1. Flags

| Field | Observed effect (hardened performance tier) |
|---|---|
| `ObjectStorage:false` | Makes the performance tier block: the volume is diskPurpose 2 instead of 3, a workspace is added (`workspaceGB`), and the performance tier has no immutability overhead and 0 PUTs. |
| `Blockcloning` | Must be true for XFS fast clone. With false, the local tier goes from 47.9 to 319.7 (`copy-noBC`). |
| `useVDV` | No effect on any figure (`copy-useVDV` = `copy`). It takes part in the archive validation gate (see 6). |
| `isCapTierVDCV` | No effect on any figure (`copy-noVDCV` = `copy`, `move-noVDCV` = `move14`). It gates validation: with it and `useVDV` both false, the API accepts `archiveTierDays:30` (`arch-move-ad30-noflags` returns 29.667 archive) and 3 monthlies (archive 0, no error). With `isCapTierVDCV:true` both return HTTP 400. |
| `immutablePerf` / `immutablePerfDays` | No effect on a block tier: `hr-immPerfOff` = `hr-only`, and `move-ip60` and `move-ipOff` = `move14`. In this API, a hardened repository looks the same as plain XFS with fast clone. |
| `copyCapacityTierEnabled` | Adds the capacity tier as a copy of the performance tier's points. The local tier is unchanged. |
| `moveCapacityTierEnabled` | Moves points older than the operational restore window to the capacity tier. |
| `capacityTierDays` | Only used with move; copy ignores it (`copy-ctd7` = `copy-ctd35` = `copy`). With move, the local tier keeps 14 points for 3, 7 and 14 (all identical), 21 points for 20, and 35 points for 30 and 35. It looks rounded up to whole weeks, with a minimum of 14. |
| `immutableCap` / `immutableCapDays` | These drive the capacity tier overhead, see 3. They don't change `archive_tb`, and they don't change the archive points' `isImmutable` flags (all true at both 30 and 180; `arch-move-ic30-pts` vs `-ic180-pts`). The API accepts 20, below the Vault minimum (`move-ic20`, overhead 4.785 = 30 × increment). |
| `archiveTierEnabled` / `archiveTierDays` / `archiveTierStandalone` | Same behaviour as today, see 5. |

**The archive's immutability has no input.** Today `build_vm` sends `immutableCapDays = archive_immut` (180) when archive is on. In a SOBR request that field is the capacity tier's immutability, so sending 180 inflates the capacity tier from 27.4 to 51.4 TiB (`arch-move` vs `arch-move-ic180`), while `archive_tb` stays 28.869. A topology B request must send the capacity tier's own immutability. The archive's 180 days can't be expressed and changes nothing.

### 2. Result fields

| Tier | Field | Notes |
|---|---|---|
| Local (hardened) performance tier | `volumes[diskPurpose==2].diskGB / 1024` = `totalStorageTB` | = Σ performanceTier `backupCapacity` + `workspaceGB/1024`. Examples: 7.05 + 5.25 = 12.30 (`hr-10tb`), 70.5 + 24.55 = 95.05 (`hr-100tb`). |
| Vault capacity tier | `volumes[diskPurpose==13].diskGB / 1024` | = capacity points (with shared blocks) + `capacityTierImmutabilityTaxGB/1024`. Example: copy without immutability 37.004, plus 6.38 = 43.384. |
| Vault Archive | `volumes[diskPurpose==4].diskGB / 1024` | Unchanged from today's `archive_tb`. |
| Overheads | `performanceTierImmutabilityTaxGB` (always 0 here), `capacityTierImmutabilityTaxGB` | |

- **`totalStorageTB` doesn't mix tiers.** It is the local tier only, in every SOBR run. In `copy`, for example, it is 47.934, which is diskPurpose 2, while diskPurpose 13 is a separate 43.384.
- **Workspace does not scale in proportion to `--tb`:** 5.25 at 10 TiB, 10.93 at 31.9 and 24.55 at 100 (no GFS). So reference.md's "storage scales in proportion to `--tb`" doesn't hold for the local figure, though it still holds for the capacity tier (10 TiB 9.05, 100 TiB 90.5). (This also matters for #22.)
- **`restorePoints[]` gets `pointType:"capacityTier"`,** alongside `performanceTier` and `archiveTier`. In copy mode with archive, the capacity point at day 7 has `flags:""` (`arch-copy-pts`), which `compact_points` would print as `?`.

### 3. Block generation and immutability overhead

The capacity tier overhead is the daily increment (0.1595 TiB here) × (`immutableCapDays` + `blockGenerationDays`):

| Run | immutableCapDays | blockGenerationDays | `capacityTierImmutabilityTaxGB`/1024 |
|---|---|---|---|
| `copy` (Azure) | 30 | 10 | 6.38 (= 40 × 0.1595) |
| `copy-aws` | 30 | 30 | 9.57 (= 60 × 0.1595) |
| `copy-immcap60` | 60 | 10 | 11.165 (= 70 × 0.1595) |
| `copy-immcap180` | 180 | 10 | 30.305 (= 190 × 0.1595) |
| `move-ic20` | 20 | 10 | 4.785 (= 30 × 0.1595) |

- **It doesn't depend on retention:** `copy-d60` (days 60) also gives 6.38.
- **It doesn't depend on policy:** copy, move and both all give the same overhead.
- **Block generation is the request's `blockGenerationDays`,** so the CLI's VBR 10 / 30 applies unchanged. Help Center says 30 days for Amazon S3 and 10 for other object storage ([Block Generation](https://helpcenter.veeam.com/docs/vbr/userguide/block_gen.html?ver=13)).
- **Block generation has no effect on the local tier:** `hr-only-aws` = `hr-only`.

**The two Vault positions use different overhead formulas** (same 31.9 TiB, 30 days, 5W/12M/3Y, Azure, no archive):

| Vault position | Vault TiB | Overhead |
|---|---|---|
| Performance tier (`vaultperf-az`: `useVDV`, `ObjectStorage` true) | 37.483 | `performanceTierImmutabilityTaxGB` 1.595 = 10 × increment. Unchanged with `immutablePerfDays` 60 and days 60 (`vaultperf-imm60-d60`). |
| Capacity tier, copy (`copy`) | 43.384 | `capacityTierImmutabilityTaxGB` 6.38 = (30 + 10) × increment |

These figures are recorded as observed, without interpretation.

### 4. PUTs (`transactions.*TierTransactions`, thousands per month, first / final)

| Run | performance | capacity | archive |
|---|---|---|---|
| `copy`, `move14`, `both14` (Azure, immutable capacity tier) | 0 / 0 | 104,139.75 / 109,714.67 | 0 / 0 |
| `copy-aws`, `move-aws` | 0 / 0 | 42,815.58 / 42,815.5 | 0 / 0 |
| `copy-noImmCap`, `move-noImmCap` | 0 / 0 | 12,153.42 / 9,365.92 | 0 / 0 |
| `move35` / `move-ctd30` (immutable) | 0 / 0 | 85,240.75 / 93,798.25 | 0 / 0 |
| `move-ctd35-noimm` | 0 / 0 | 1,616.75 / 1,811.92 | 0 / 0 |
| `arch-move`, `arch-copy`, `arch-both` | 0 / 0 | 104,139.75 / 109,714.67 | 2.5 / 3.33 |
| control: Vault as performance tier (`vaultperf-az`) | 12,710.92 / 3,122 | 0 / 0 | 0 / 0 |

- **The local block tier reports 0 PUTs.**
- **Capacity tier PUTs** scale with `sourceTB` (10 TiB gives 32,645.75 / 34,393.42, which is 104,139.75 × 10 / 31.9). They don't change with retention or GFS (`copy-nogfs` gives the same 104,139.75 / 109,714.67).
  - They depend on immutability and block generation: Azure with immutability gives about 8.5× the figure without it.
  - With move, they also depend on `capacityTierDays`.
  - These figures are an order of magnitude above the Vault-performance control for the same data. Treat them as unverified until a UI capture confirms them.
- **Archive PUTs** match today's Vault-performance archive case (2.5 / 3.33).

### 5. Copy vs move, and archive

Figures in TiB, from diskPurpose 2 / 13 / 4. The performance tier is the local hardened repository.

| Run | Policy | Local | Vault capacity | Vault Archive | Points (perf / cap / arch) |
|---|---|---|---|---|---|
| `hr-only` | none | 47.934 | 0 | 0 | 55 / – / – |
| `copy` | copy | 47.934 | 43.384 | 0 | 55 / 55 / – |
| `move14` | move, window 14 | 28.954 | 41.151 | 0 | 14 / 41 / – |
| `move35` | move, window 35 | 32.303 | 37.801 | 0 | 35 / 20 / – |
| `both14` | copy + move | 28.954 | 43.384 | 0 | 14 / 55 / – |
| `arch-copy` | copy + archive | 47.934 | 29.667 | 28.869 | 55 / 43 / 12 |
| `arch-move` | move + archive | 28.954 | 27.434 | 28.869 | 14 / 29 / 12 |
| `arch-both` | both + archive | 28.954 | 29.667 | 28.869 | 14 / 43 / 12 |
| `arch-move-std` | move + standalone archive | 28.954 | 27.434 | 191.4 | 14 / 29 / 12 |
| `arch-move-ad180` | move, archive window 180 | 28.954 | 29.827 | 26.477 | 14 / 32 / 9 |
| `arch-move-aws` | move + archive, BG 30 | 28.954 | 30.624 | 28.869 | |
| `arch-only-noCap` | archive, no capacity tier | 47.934 | 0 | **0** (no error) | 55 / – / – |

- **Copy.** The local tier keeps every point, including all the GFS points (M2–Y3), as it would with no capacity tier. The capacity tier mirrors those points. With archive on, GFS points older than the archive window leave the **capacity** tier, while the local copies stay.
  - This matches the docs: "If the capacity tier copy policy is enabled, the original file stays on the performance tier ... moves that copy from the capacity tier to the archive tier" ([Archive Tier Data Transfer](https://helpcenter.veeam.com/docs/vbr/userguide/archive_data_transfer.html?ver=13)).
- **Move.** The local tier keeps the active chain up to the window, ending at a 15.95 TiB full. The capacity tier holds the older dailies and GFS points, starting from its own full.
- **Both.** Local as with move, capacity as with copy.
- **Archive works with copy-only.** It gives the same `archive_tb` whatever the capacity policy, and the same 28.869 as today's Vault-performance case. Docs: with a capacity tier, archiving always moves from the capacity tier, and the archive copy policy is only for direct transfer from the performance tier ([Archive Tier Policies](https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier_policies.html?ver=13)).
- **Archive needs a capacity tier when the performance tier is block** (`arch-only-noCap`). This matches the docs: Vault Archive can be an archive extent "only if the source performance or capacity tier consists of Veeam Data Cloud Vault" ([Vault limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html?ver=13)). The CLI must require a capacity tier before it allows archive with a local performance tier.
- **Platform.** The API accepted archive with block generation 30 (AWS, `arch-move-aws`). The CLI's Azure-edition rule still has to be enforced, and in topology B it applies to the Vault capacity tier.

### 6. API validation has changed since CLAUDE.md was written

CLAUDE.md says the calculator enforces no Vault rules. As of 2026-12-02, `/VmAgent` returns HTTP 400 `{success:false, messages:[...]}` in these cases:
- `archiveTierDays` below 90: "Vault Archive requires a move period of at least 90 days before backups are archived." (`arch-move-ad89`, and also with Vault as the performance tier, `vaultperf-arch-ad60`).
- GFS that doesn't reach 180 days (3 monthlies): "Vault Archive requires at least one GFS period to retain 180 days or more (≥26 weeks, ≥6 months, or ≥1 year)." (`arch-move-m3`, `vaultperf-arch-m3`).

Both checks are skipped when `useVDV` and `isCapTierVDCV` are both false. The API still enforces neither of these: capacity immutability below 30 days (`move-ic20`), and archive with AWS block generation (`arch-move-aws`).

## Known gaps: VBR behaviour the API doesn't model

1. **A hardened repository with move.** "You will not be able to move immutable backup files ... Veeam Backup & Replication will copy such backup files to the capacity tier. When the immutability time period is over, Veeam Backup & Replication will delete these files from the performance extent" ([Hardened Repository as Performance Extent](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_sobr.html?ver=13)).
   - The API ignores `immutablePerfDays`: `move-ip60` = `move14`, with a 14-point local tier, even though the hardened repository is immutable for 30 or 60 days.
   - So with move, the local figure is too low whenever `capacityTierDays` is shorter than the hardened repository's immutability.
   - One possible mitigation for the spec to decide: send `capacityTierDays` ≥ the hardened immutability. With 30, the local tier is 35 points and 32.303 TiB (`move-ctd30`).
2. **Copy with an immutable capacity tier.** "Veeam Backup & Replication does not delete backup files from the performance extent while their immutable copies exist in the capacity extent" ([Immutability for Capacity Tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_capacity_tier.html?ver=13)). The API's local tier doesn't change with `immutableCapDays`: `copy-immcap180` gives 47.934, the same as `copy`.
**How much this under-sizes the local tier** (31.9 TiB, no GFS unless stated). I used a longer local retention as a stand-in for files that VBR would hold locally:

| Case | API local | Proxy for VBR's hold | Proxy local | Gap |
|---|---|---|---|---|
| Copy, days 14, capacity immutability 30 (`copy-d14-ic30`) | 30.07 | local held for immutability + BG = 40 days (`hr-d40-nogfs`) | 34.54 | about 4.5 TiB (13%) |
| Copy, days 14, capacity immutability 90 (`copy-d14-ic90`) | 30.07 (unchanged) | held about 100 days | not run | larger |
| Move, window 14, hardened immutability 30, 5W/12M/3Y (`move14`) | 28.95 | window ≥ hardened immutability (`move-ctd30-gfs`) | 32.30 | about 3.3 TiB (12%) |

- **Under move, the docs also say GFS retention is ignored and full files keep the hardened repository's immutability** (Hardened Repository as Performance Extent, above). The API moves GFS points to the capacity tier as usual, so it can't express this either.
- **When job retention already covers capacity immutability + BG** (days ≥ 40 at 30 / 10), the copy gap is zero: `copy-d40-nogfs` local 34.54 = `hr-d40-nogfs`. Retention below 30 days is allowed on a local hardened repository, but Vault rejects it.

**Archive and capacity-tier immutability.**
- Behind a hardened performance tier, archive is reached only through the Vault capacity tier. It is always a move at the archive window, which the API itself now forces to ≥ 90 days (finding 6).
- Raising capacity immutability above the archive window doesn't hold points in the capacity tier. Compare `arch-move-ic120` with `arch-move`, and `arch-copy-ic120` with `arch-copy`:
  - The capacity tier keeps the same points (29 and 43).
  - The archive is unchanged: 12 points, 28.869.
  - Only the flat overhead grows, to 20.735 = (120 + 10) × 0.1595.
- In the move-window-30 run (`move-ctd30-ip30-gfs-pts`), the capacity-tier dailies are flagged not immutable and its GFS points are flagged immutable. The figures don't change.

3. **Capacity tier GFS immutability.** From 13.2, GFS immutability in the capacity tier extends to the GFS expiration date plus block generation (same page). The API's overhead is a flat (`immutableCapDays` + BG) × increment. All capacity points are flagged `isImmutable`, but no GFS-length overhead is added.

## Worked live figures (candidates for `tests/live_cases.json`)

Today's live cases are CLI argument lists, and these options don't exist in the CLI yet, so the cases are recorded as payload changes from the base above.
Expected values are TiB at 1 dp:
- local = `totalStorageTB` (diskPurpose 2)
- cap = diskPurpose 13
- arch = diskPurpose 4

| # | Change from base (31.9 TiB, 30d, 5W/12M/3Y, BG 10 unless stated) | local | cap | arch |
|---|---|---|---|---|
| 1 | none (hardened repository only) | 47.9 | – | – |
| 2 | `copyCapacityTierEnabled:true` | 47.9 | 43.4 | – |
| 3 | `copyCapacityTierEnabled:true`, BG 30 (AWS) | 47.9 | 46.6 | – |
| 4 | `moveCapacityTierEnabled:true` (window 14) | 29.0 | 41.2 | – |
| 5 | `moveCapacityTierEnabled:true, archiveTierEnabled:true` | 29.0 | 27.4 | 28.9 |
| 6 | `copyCapacityTierEnabled:true, archiveTierEnabled:true` | 47.9 | 29.7 | 28.9 |
| 7 | `moveCapacityTierEnabled:true, copyCapacityTierEnabled:true, archiveTierEnabled:true` | 29.0 | 29.7 | 28.9 |
| 8 | 10 TiB, 30d, 12 monthlies only, `moveCapacityTierEnabled:true, archiveTierEnabled:true` | 10.9 | 8.6 | 7.3 (7.25) |
| 9 | `moveCapacityTierEnabled:true, archiveTierEnabled:true, archiveTierDays:30` | HTTP 400 (move period) | | |

- **Case 8's archive is 7.25**, which sits on a rounding boundary. Prefer cases 5 to 7 for exact-line assertions.
- **Case 5 overhead:** `capacityTierImmutabilityTaxGB`/1024 = 6.38, Azure.
- **Case 5 PUTs:** capacity 104,139.75 / 109,714.67 (thousands), archive 2.5 / 3.33.

## Experiment method

- A scratch Python script (stdlib `urllib`) POSTed the base payload with one or two fields changed per run.
- From each response it pulled out:
  - `totalStorageTB`
  - `volumes[]` grouped by `diskPurpose`
  - both `*ImmutabilityTaxGB` fields
  - `workspaceGB`
  - `transactions`
  - per-tier `restorePoints` counts and sums
- The run names above are the labels used in those batches.
