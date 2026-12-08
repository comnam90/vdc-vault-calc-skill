# Veeam Vault sizing: reference

Read this when the user asks *why* a number is what it is, or before using `--points` or `--raw`. Flags and defaults are in `vcalc.py schema`, not here. Everything here was observed from the public calculator API.

## How each result is calculated

**VM/Agent**
- **Daily increment** = source TB × (1 − reduction%) × change%. With 31.9 TB, 50% and 1%, that's 0.16 TB.
- **`vault_tb`** = performance tier restore points + immutability overhead. This is the API's `totalStorageTB`.
- **`immut_overhead_tb`** = one daily increment × block generation days (Azure 10, AWS 30). It is already included in `vault_tb`. It does not depend on `--immut`, provided retention covers the immutability period.
- **`archive_tb`** = every restore point moved to Vault Archive. The API has no field for it; the CLI adds up the archive disk entries, the same way the web UI does.
- **`capacity_tb`** is only printed when a capacity tier is present. Plain `vm` never enables one; a SOBR's Vault capacity tier is its `vault_tb` (see below).
- **`puts_k_mo_*`** are thousands of PUTs per month, shown as first month / steady state.

**Hardened repository (`vm --repo hardened`)**
- **What it sizes:** a VM/Agent primary backup on a local Veeam Hardened Repository (XFS block cloning, immutable), with no Vault. The request turns object storage and the Vault flags off, and block cloning and immutability on.
- **`local_tb`** = the restore points + the working space. This is the API's `totalStorageTB`, which equals the block-repository disk entry (`diskPurpose` 2). It's on-premises storage, not Vault, so never quote it as Vault or add it to a Vault total. For 31.9 TiB at the defaults, it's 33.4, the same as the web UI's Advanced mode ("Repository 33.4 TB").
- **`workspace_tb`** = the calculator's working space (the web UI's "Working space", 10.93 TB here). It's already included in `local_tb`, as `immut_overhead_tb` is in `vault_tb`. Here it is about a third of `local_tb`. Two things about it look like calculator quirks, so mention them if the figure is questioned:
  - **It rises with compression.** It depends only on the source size and `--reduction`: 31.9 TiB at 80% gives `local_tb=26.5 workspace_tb=17.5`, and at 0% it's 0.
  - **It ignores growth.** The restore points grow and the working space doesn't: 10% with `--forecast-years 3` gives `local_tb=40.9` in year 3, with `workspace_tb` still 10.9.
- **Retention chains.** A block repository keeps whole forward-incremental chains, so 30 days holds 42 points (six weekly chains) where Vault holds 35. Synthetic fulls are block-cloned, so each costs about one increment. GFS points are block-cloned fulls too: 5W/12M/3Y gives `local_tb=47.9`.
- **Immutability adds nothing.** There's no overhead key: the calculator adds no storage for the lock, at any `--immut`, and only marks which points are locked. Block generation has no effect either, which is why `--platform` is rejected without `--capacity`.
- **Why `--days` ≥ `--immut`.** VBR locks the whole active chain until the last point's date plus the immutability period, and keeps files until their lock expires ([How Immutability Works](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html)). The calculator doesn't model that, so a lock longer than retention would give a figure that's silently too low. When retention covers the lock, whole-chain retention also covers the active chain's lock.
- **Immutability range:** 7–9999 days, the range VBR accepts for a hardened repository ([Add Hardened Repository](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_add_console_repository.html)). The default is 7, as in [Add-VBRBackupRepository](https://helpcenter.veeam.com/docs/vbr/powershell/add-vbrbackuprepository.html). The Vault 30-day minimums don't apply. The 0.1% change floor does.
- **No PUTs:** a block repository makes no object-storage PUTs.
- **With Vault copies (topology A):** `vm --repo hardened --copy "..."` adds backup copy jobs to Vault, sized exactly as for a Vault primary (see Backup copy jobs). The primary line is `target=primary repo=hardened local_tb=... workspace_tb=...`, with no platform, and `total` sums the Vault copies only.

**SOBR with a Vault capacity tier (`vm --repo hardened --capacity copy|move|both`, topology B)**
- **What it sizes:** a scale-out backup repository with the hardened repository as its performance tier and Vault as its capacity tier. It's one line, from one request unless the move window splits it (below): `repo=hardened capacity=<policy> platform=<p> local_tb=... workspace_tb=... vault_tb=... immut_overhead_tb=...`. Each request is the hardened repository's, plus the capacity tier policy, the move window and the capacity tier's immutability.
- **`local_tb`** and **`workspace_tb`** are the hardened tier, as above (`totalStorageTB` is the local tier only in a SOBR request).
- **`vault_tb`** is the Vault capacity tier: its disk entry (`diskPurpose` 13), immutability overhead included. It counts as Vault, and `total` adds it with `--copy`.
- **Policies.** `copy` keeps every point on the hardened repository and copies them all to Vault, so `local_tb` is the same as with no capacity tier. `move` keeps the active chain up to the window locally and moves older dailies and GFS points to Vault. `both` is local as with `move`, Vault as with `copy`. For `--tb 31.9 --weeks 5 --months 12 --years 3` on Azure at the defaults: copy 47.9 local / 43.4 Vault, move 29.0 / 41.2, both 29.0 / 43.4 (on AWS: 46.6, 44.3 and 46.6 Vault).
- **Move window (`--move-days`, default 14).** VBR accepts any window from 0 ([Step 5. Add Capacity Tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier_web.html)). The calculator floors the local tier at 14 points and rounds the window up to whole weeks, so windows up to 14 days give the same figures. `copy` has no window, so `--move-days` with `copy` exits 2. VBR allows a window shorter than the hardened lock, but then locked backups stay local until the lock expires ([Hardened Repository as Performance Extent](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_sobr.html)), which one request can't size. So when `--move-days` < `--immut` (move or both), the CLI sends two requests for the one target and still prints one line:
  - **the local request** has window `max(--move-days, --immut)` (that is, `--immut`) and no archive, and supplies `local_tb`, `workspace_tb` and the performance-tier `--points`;
  - **the real-window request** has `--move-days` as given, and supplies `vault_tb`, `immut_overhead_tb`, the archive figures and the capacity and archive `--points`.
  - It prints one stderr line, exit 0, with stdout unchanged: `warning: <target>: --immut (N) > --move-days (M): locked backups stay on the hardened repository until their lock expires; local_tb sized with an N-day window`. Pass it on: it explains why `local_tb` is higher than the window suggests.
  - The two windows overlap: points younger than the lock are counted both locally and in Vault, because VBR has moved them to Vault but can't delete the locked local copies yet. Neither figure is understated.
  - For `--tb 31.9 --weeks 5 --months 12 --years 3 --capacity move --immut 30`: 32.3 local / 41.2 Vault (the 14-day window alone gives 29.0 local; the Vault figure is the same). With `--archive`: 32.3 local / 27.4 Vault / 28.9 archive.
  - `--dry-run` and `--raw` print one line per request, `tier=capacity` (the real window) first, then `tier=performance` (with `--copy`, after `target=<name>`; with `--forecast-years`, after `year=<y>`).
  - **With `--forecast-years`,** each year sends both requests and prints one line, and the warning prints once, not once per year. Example (a weekly live case): `vm --repo hardened --tb 31.9 --weeks 5 --months 12 --years 3 --capacity move --move-days 7 --immut 14 --growth 10 --forecast-years 2` gives `year=1 gfs=5w/12m/1y repo=hardened capacity=move platform=azure local_tb=30.8 workspace_tb=10.9 vault_tb=40.2` and `year=2 gfs=5w/12m/2y repo=hardened capacity=move platform=azure local_tb=32.7 workspace_tb=10.9 vault_tb=47.7`, plus one warning line. With `--copy`, each year's `total` adds the SOBR's `vault_tb`, never `local_tb`.
  - `copy` has no window, so it never splits.
- **Capacity tier immutability (`--capacity-immut`, default 30, 30–999,** the Vault range in [Veeam Data Cloud Vault Considerations and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html)**).** It's the Vault capacity tier's own lock, separate from the hardened `--immut`. `--days` must be at least 30 and at least `--capacity-immut`, as for every Vault target.
- **`immut_overhead_tb`** is the calculator's capacity tier overhead: daily increment × (`--capacity-immut` + block generation), 6.4 at Azure's 10 days and 9.6 at AWS's 30 in the example. It doesn't depend on retention or policy. This is the pre-13.2 model, where capacity tier backups are immutable for the period set on the repository. VBR 13.2 changed capacity tier immutability to follow retention plus block generation ([Immutability for Capacity Tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_capacity_tier.html)); the calculator doesn't model 13.2 yet, and the CLI reports its figure as is.
- **Platform** sets the capacity tier's block generation (Azure 10, AWS 30), and only changes `vault_tb` and the overhead. The hardened tier has none.
- **No capacity tier PUTs.** The calculator reports about ten times the PUTs of Vault as a performance tier for the same data, which hasn't been verified, so the CLI leaves them out. The hardened tier makes no PUTs.
- **VBR 13.2 copy-mode local hold (not modelled).** On 13.2, with the copy policy to an immutable Vault capacity tier, VBR keeps local files until their Vault copies' immutability expires (same page, "Immutability in Copy Mode"). When `--days` ≥ `--capacity-immut`, that's at most one Vault block generation beyond retention. Earlier builds don't do this, and the calculator doesn't model it, so mention it only if a 13.2 customer questions `local_tb`. 13.2 support is tracked in [issue #29](https://github.com/comnam90/vdc-vault-calc-skill/issues/29).
- **Vault Archive (`--archive`).** With a capacity tier, VBR always archives from the capacity tier ([Archive Tier Policies](https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier_policies.html)), so Vault Archive needs `--capacity`, and Azure, because it needs an Azure-edition Vault tier in front of it ([Veeam Data Cloud Vault Considerations and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html)). The usual archive rules apply (`--archive-days` ≥ 90, `--archive-immut` ≥ 180, and weeks ≥ 26, months ≥ 6 or years ≥ 1), and `--standalone` works. The line adds `archive_tb=... puts_k_mo_arch=...`. In the SOBR example above (`--tb 31.9 --weeks 5 --months 12 --years 3 --capacity move|copy|both --archive`), `archive_tb` is 28.9 for every policy, as with Vault as the performance tier. The archived GFS points leave the capacity tier, so `vault_tb` drops: move 27.4, copy and both 29.7; `local_tb` doesn't change. With `--copy`, `total archive_tb` adds the SOBR's archive to the copies'.
- **Archive immutability isn't sent.** The request has one capacity-side immutability field, which plain `vm --archive` fills with `--archive-immut`. In a SOBR that field is the capacity tier's lock: sending the archive's 180 days nearly doubled the capacity tier in the move example, and left `archive_tb` unchanged (checked 2026-12-03). So the CLI checks `--archive-immut` but always sends `--capacity-immut`. The web UI does the same: in Advanced mode it has no archive immutability input, and its move + archive request and figures match the CLI's (checked 2026-12-03). As for Vault as the performance tier, the archive's immutability wouldn't change `archive_tb` anyway (see Immutability periods).

**NAS/Object**
- **`vault_tb`** = the steady state after retention fills: primary chain + GFS + block generation overhead. With `--forecast-years`, each year's source is grown at `--growth`% first (see Sizing period).
- **`vault_tb_m1`** = storage at the end of month 1.
- **`gfs_tb`** = the weekly, monthly and yearly share of `vault_tb`.
- **`puts_mo`** = raw PUT counts per month (month 1 / final). Unlike VM, these are *not* thousands.
- **Immutability adds to retention.** For unstructured data, the immutability countdown begins when VBR "marks some old file versions and their data blocks for deletion" under the job's retention ([Unstructured Data Backups in Immutable Repositories](https://helpcenter.veeam.com/docs/vbr/userguide/unstructured_data_backup_in_immutable_repo.html); the same in earlier v13 builds). So `--immut` may exceed `--days`, unlike `vm`. The calculator sizes it this way: each day of retention and each day of immutability adds one daily increment. For 50 TiB, 30 days with 180 days of immutability gives 94.5 TiB, the same as 180 days with 30; 180 with 180 gives 128.2. Sizing 180 days of retention to cover a 180-day lock would overstate Vault by more than a third.
- **No retention minimum.** Vault's minimums are on immutability only (30 days Vault, 180 Vault Archive, [Veeam Data Cloud Vault Considerations and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html)), so `nas` accepts any `--days` from 1. `--immut` ≥ 30 still applies.
- **GFS points.** On object storage a GFS point stays locked for its GFS retention, or for the repository's immutability period if that option is set, plus block generation ([Long-Term Retention (GFS) for Unstructured Data Backups](https://helpcenter.veeam.com/docs/vbr/userguide/unstructured_data_backup_gfs.html)). The GFS points are kept for their own retention anyway, and `gfs_tb` doesn't change with `--immut` (as of 2026-12-04), so nothing changes for sizing.
- **The web UI is stricter.** As of 2026-12-04 the Vault NAS/Object tab won't accept immutability longer than retention (it shows "Immutability should not be longer than retention days" and won't estimate), and its immutability field takes at most 90 days. So a CLI figure with `--immut` above `--days` can't be reproduced there. The mirrored case is the check: the UI's 180 days with 30 days of immutability gives 94.5, and the request matches the CLI's.

**Cloud (VB for Azure / VB for AWS VM backups to Vault)**
- **`vault_tb`** is the VM object (backup) tier from the official VB for Azure/AWS calculator (`/PublicCloud`), including the immutability overhead. No calculator models Vault for these products directly, so say once where the figure comes from.
- **Block generation is the appliance's**, which the calculator applies itself and can't be overridden: Azure 10 days, AWS 25. VBR writing to Vault uses 10/30 instead (the `vm` and `nas` commands, and a VBR backup copy job of these backups). That's why `cloud --platform aws` sizes a little smaller than `vm --platform aws` for the same policy. For 31.9 TiB, 5W/12M/3Y: `cloud` gives Azure 37.5 and AWS 39.9 TiB, while `vm` gives 37.5 and 40.7.
- **Immutability follows retention.** VB for Azure and VB for AWS lock each backup for its retention plus block generation (Azure 10, AWS 25): "the immutability period is set based on the retention policy configured in the backup policy settings" ([Azure: Immutability](https://helpcenter.veeam.com/docs/vbr/userguide/azure_immutability.html), [AWS: Immutability](https://helpcenter.veeam.com/docs/vbr/userguide/aws_immutability.html)). There's no separate setting: the add-vault wizard's *Make backups immutable for the entire duration of their retention policy* check box can't be cleared ([Azure](https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_vdc_console_settings.html), [AWS](https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_vault_settings.html)). So `cloud` has no `--immut` (it exits 2), and the CLI sends `--days` as the calculator's immutability. A user's "90 days immutable" on a 30-day policy is really a question about retention: ask which they mean.
- **No Vault Archive.** The only route is a VBR backup copy job to a SOBR of Azure-edition Vault plus Vault Archive: `cloud ... --copy "...,archive"` (see Cloud to Vault Archive below).
- **Change floor.** As of 2026-12-02 the calculator reads `--change 0` as 1% (identical figures), and below 0.1% it scales the whole result down: 10 TiB at 0.05% gives 2.6 TiB, less than one 5 TiB full. From 0.1% up it's linear. The VM calculator (`/VmAgent`) has the same floor (10 TiB, 30 days: 0 and 1% both give 7.2, 0.01 gives 0.5, 0.05 gives 2.6, 0.1 gives 5.2). The CLI rejects `--change` below 0.1 for `vm` and `cloud`, and so for their copies. The NAS calculator (`/Unstructured`) doesn't show it (10 TiB: 0 gives 9.0, 0.05 gives 9.3, 0.1 gives 9.6), so `nas` accepts any change rate.
- **Not used:** the response's monthly capacity fields, which don't apply AWS's 25-day block generation, and `snapResults` (snapshot storage, out of scope).
- **Hybrid `--points`.** `/PublicCloud` returns no restore points, so `cloud --points` makes a second request to the VM calculator (`/VmAgent`) with the same policy, the Vault flags and the appliance's block generation (10 or 25), and prints that request's points in the `vm --points` format. `vault_tb` still comes from `/PublicCloud`, and the second request isn't used for PUTs. As of 2026-12-02 the two engines agree exactly. The second request's immutability is `--days` too. If the VM total minus the cloud `vault_tb` is more than 0.05 TiB either way (compared unrounded), the first line adds **`points_drift_tb=<x>`** (signed, 2 dp; positive means the VM engine is higher). That means the hosted calculators have drifted apart: quote `vault_tb`, and treat the points layout as approximate. `--dry-run` and `--raw` print both requests or responses, `/PublicCloud` first (with `--copy`, both are labelled `target=primary`). Copies print their own VM response's points and add no request.

## Sizing period (`--forecast-years N`)
The sizing period is the span a result covers, such as the first year or a three-year term. It's separate from retention: GFS retention can run past it, and then only the restore points kept by the end of the period are sized.
- **One row per year.** For each year *y* = 1..N (N is 1–10) the CLI sends one request: the source grown for *y* years at `--growth`%, and GFS capped at weeks = min(W, 52·*y*), months = min(M, 12·*y*), years = min(Y, *y*) (plus migrated history, below). Daily retention, immutability and archive settings don't change. Each line opens with `year=<y> gfs=<w>w/<m>m/<y>y`, the capped retention it sized, then the usual keys. `--format json` prints one array of rows, each with `year` and `gfs`; `--dry-run` and `--raw` print one `year=<y> <json>` line per request.
- **Example** (a weekly live case): `vm --tb 100 --days 35 --weeks 5 --months 12 --years 7 --growth 10 --forecast-years 3 --archive` gives `year=1 gfs=5w/12m/1y vault_tb=81.9 archive_tb=79.8`, `year=2 gfs=5w/12m/2y vault_tb=90.1 archive_tb=98.6` and `year=3 gfs=5w/12m/3y vault_tb=99.2 archive_tb=120.5`. Without `--forecast-years`, the same command sizes all 7 yearlies on today's 100 TiB.
- **`--forecast-years 0` (the default)** sizes full retention on today's source, and `--growth` has no effect.
- **Migrated history (`--migrated-years H`, default 0).** The years of existing backups brought into Vault at the start of the sizing period. Their GFS points count as already kept, so every cap adds H: weeks = min(W, 52·(*y*+H)), months = min(M, 12·(*y*+H)), years = min(Y, *y*+H). Growth still runs *y* = 1..N. It needs `--forecast-years` 1–10 (exit 2 otherwise, even at 0), and copies inherit it. Example (a weekly live case): the command above with `--migrated-years 2` gives `year=1 gfs=5w/12m/3y vault_tb=81.9 archive_tb=99.6`, `year=2 gfs=5w/12m/4y vault_tb=90.1 archive_tb=120.4` and `year=3 gfs=5w/12m/5y vault_tb=99.2 archive_tb=144.4`.
- **It isn't the web UI's projection years.** The calculator grows the source for the projection years, then sizes full GFS retention on it as if every point existed from day one. The CLI's year-N line equals the UI only when the caps don't bite (N + H ≥ Y, and the weeks and months fit). To reproduce the UI, pass `--migrated-years` ≥ the GFS retention years (with weeks ≤ 52·H and months ≤ 12·H): every year then sizes full retention, as the calculator does. With `--migrated-years 7`, the example above gives `gfs=5w/12m/7y` every year (`year=3 gfs=5w/12m/7y vault_tb=99.2 archive_tb=168.4`). Or set the UI's projection years to *y* and its GFS to the `gfs=` values on that line.
- **With `--copy`:** every target is sized once per year; see Backup copy jobs.
- **SOBR (`--capacity`):** sized per year like any target; a split move window sends both requests each year and warns once (see SOBR).
- **`--points`:** the final year's restore points only (see Reading `--points`).

## What moves the numbers
- **One full backup per tier.** The oldest point in each tier holds a whole full: 15.95 TB for 31.9 TB at 50% reduction. The other GFS points only hold changed blocks: 0.8 TB for a monthly and 2.87 TB for a yearly in the example below. Adding GFS points grows storage roughly linearly; adding a tier adds another full.
- **Platform.** AWS's 30-day block generation triples the immutability overhead compared with Azure's 10 days. For 31.9 TB with 30 days: Azure 23.0 TB, AWS 26.2 TB. The GFS and archive example below runs on Azure only (see Archive tier).
- **Archive tier.** Moving GFS points older than `--archive-days` to Vault Archive takes them out of `vault_tb` but adds a new full in the archive tier. **`--standalone`** makes every archived point a full: 28.9 TB becomes 191.4 TB in the example below. Only use it when the user asks for standalone archives. Vault Archive is Azure only: VBR needs an Azure-edition Vault performance tier (or capacity tier, in a SOBR) in front of it, and the web UI hides archive for AWS. The CLI rejects `--archive --platform aws` (exit 2) before calling the API.
- **Growth.** It compounds annually, so 15.87% over 5 years roughly doubles the source size before sizing. It only applies with `--forecast-years`: without it the source is sized as it is today.
- **Immutability periods.** VBR minimums: 30 days for Vault and 180 days for Vault Archive; the archive move period is at least 90 days. Higher values are allowed. Above the minimum, `vm` `--immut` doesn't change `vault_tb` as long as retention covers it; `nas` adds a daily increment per day of it (see NAS/Object). With Vault as the performance tier, `--archive-immut` is sent to the API (a SOBR never sends it, see above), but as of 2026-11-16 it only marks which points are immutable; it doesn't change `archive_tb`.
- **If results change** for the same inputs, the hosted calculator has probably been updated. Report the new figures, and mention that they differ from earlier runs if the user is comparing.

## Reading `--points` (vm and cloud)
The example used throughout this file is `vm --tb 31.9 --weeks 5 --months 12 --years 3 --archive`, which gives `vault_tb=23.8 archive_tb=28.9`, the same as the web UI:
```
performance(36pts,22.17TB): D1-D6x0.16* W1x0.16* ... D31-D34x0.16 W5/M1x0.8 M2x15.95
archive(12pts,28.89TB): M3x0.8* ... M12/Y1x2.87* Y2x2.87* Y3x15.95*
```
- One line per tier: `tier(point count, tier total TB)`.
- **`D1-D6x0.16`** = six consecutive daily points, **each** 0.16 TB. Only dailies are grouped.
- **`W5/M1`** = a single point that is both the 5th weekly and the 1st monthly.
- **`*`** = immutable at the time shown.
- **D, W, M, Y** = daily, weekly, monthly and yearly. The number is the point's age in days (D) or its position (W, M, Y).
- The tier totals don't add up to `vault_tb`. `vault_tb` adds the immutability overhead, and points share blocks.
- **Hardened repository:** the points are all on the performance tier, and the line ends with **`workspace=<x>TB`**, the working space, which isn't a restore point. The tier total plus the workspace is `local_tb`: `performance(42pts,22.49TB): D1-D7x0.16* D8-D41x0.16 D42x15.95 workspace=10.93TB`.
- **SOBR:** the `performance(...)` line (with `workspace=`) is followed by a `capacity(...)` line for the Vault capacity tier, then an `archive(...)` line with `--archive`. Tiers always print performance, capacity, archive. In copy mode the calculator returns one capacity point (day 7) with no flags; it prints as a mutable daily, `D7x0.16`, although the response marks it immutable.
- **With `--forecast-years N`:** only the final year's points print, once, after the year-N line (with `--copy`, each year-N target's tiers follow its line, then `total year=N`, then the legend). Earlier years print their lines only. `--format json` puts `points` on the final year's row (or targets) only. `cloud --points` still sends its `/VmAgent` request every year, so `points_drift_tb` can appear on any year's line.

## Backup copy jobs (`--copy`)
Each `--copy "k=v,..."` adds one target, named `copy1`, `copy2` and so on in the order given. The primary is `primary`.
- **Independent runs.** Every target is its own request with its own policy and platform: a `vm` copy is a VM request, a `nas` copy is a NAS/Object request, and a `cloud` copy is a VM Vault request, because VBR writes it. A copy to AWS uses VBR's AWS block generation (30 days) even when the primary is on Azure, and a `cloud` copy uses 10/30, not the appliance's 10/25.
- **Inherited from the source (source data):** `--tb` after `--source-unit` conversion, `--change`, `--growth`, `--forecast-years`, `--migrated-years`, and for `nas` also `--type`, `--items-m` and `--sources` (when `--items-m` is omitted, both targets default to int(tb)). Setting any of them, or `source-unit`, in a spec is rejected: a copy always protects the same data.
- **NAS copies have no archive.** Vault NAS/Object has no Vault Archive, so `archive`, `archive-days`, `archive-immut` and `standalone` in a `nas` spec exit 2. NAS targets have no `--points`, as for `nas` today.
- **Compression:** `reduction` is inherited unless the spec sets it, because a BCJ can change compression.
- **Everything else** falls back to the CLI default, not the primary's value: days 30, no GFS, immut 30, platform azure, archive off, archive-days 90, archive-immut 180, not standalone. The backup window is the default 8 hours; it doesn't affect storage or PUTs (`--window` 2 to 24 all give 23.0 for 31.9 TiB, checked 2026-12-02).
- **Checking:** every target is checked with its engine's rules before any request: a `cloud` primary with the `cloud` rules, a hardened primary with the hardened repository rules, and every copy with the `vm` or `nas` rules. So a `cloud` copy's `immut` defaults to 30 and can't exceed its `days`, and archive needs `platform=azure`. Each failing target prints one `error: <target>: ...` line listing all its problems, spec errors and rule errors together, and the command exits 2. Copy rule errors name spec keys (`copy1: days must be >= 30 for Vault`), while primary errors name flags (`primary: --days ...`). A rule about a key whose value couldn't be parsed is left out, since it would only describe the default. Every target also needs values that make sense on their own: GFS counts and `reduction` of 0 or more, `--growth` above -100, a `--window` above 0, and for `nas` a `--change` of 0 or more and `--items-m` and `--sources` of 1 or more (`vcalc.py schema` lists them). If any request fails, it exits 3 and prints no target or total lines.
- **Hardened primary:** a `vm --repo hardened` primary takes copies too. Its line is `target=primary repo=hardened local_tb=... workspace_tb=...`, with no `platform=`, because it isn't Vault. A SOBR primary (`--capacity`) keeps its keys in line order, `target=primary repo=hardened capacity=... platform=... local_tb=...`, and its `vault_tb` counts in `total`. A copy spec has no repository key, so copies are always Vault.
- **Total:** `total vault_tb=... archive_tb=...` sums the Vault targets only (a hardened primary's `local_tb` never counts), using the unrounded figures, then rounds to 0.1, so it can differ by 0.1 from adding the rounded lines. `archive_tb` appears only when some target has archive. PUTs and overhead aren't totalled.
- **Other formats:** `--format json` gives `{"targets":[{"target":...,"platform":...,...}],"total":{...}}`; a hardened primary's entry has its line's keys and no `platform`. `--points` prints each target's line followed by its tiers, then the total, then the legend once. `--dry-run` and `--raw` print one `target=<name> path=<endpoint> <json>` line per request.
- **Sizing period (`--forecast-years N`):** every target is sized once per year *y* = 1..N. Each copy inherits the source grown for *y* years and caps its **own** spec's GFS at the points kept by then (weeks ≤ 52·(*y*+H), months ≤ 12·(*y*+H), years ≤ *y*+H, with H = `--migrated-years`), so a copy's caps can differ from the primary's. Output is grouped by year: for each year, one `target=<name> year=<y> gfs=<w>w/<m>m/<y>y ...` line per target in declaration order (then `platform=` unless the target is local), then `total year=<y> vault_tb=...` (plus `archive_tb` when any target archives). `--format json` gives `[{"year":1,"targets":[{"target":...,"gfs":...,...}],"total":{...}},...]`. `--dry-run` and `--raw` label each request `target=<name> year=<y> path=<endpoint>`. Example (a weekly live case): `vm --tb 20 --weeks 5 --forecast-years 2 --growth 10 --copy "months=24,years=7,archive"` gives `target=copy1 year=1 gfs=0w/12m/1y platform=azure vault_tb=16.4 archive_tb=16.0` and `total year=1 vault_tb=32.2 archive_tb=16.0`, then `target=copy1 year=2 gfs=0w/24m/2y platform=azure vault_tb=18.0 archive_tb=24.8` and `total year=2 vault_tb=35.5 archive_tb=24.8`.
- **Example** (each is a weekly live case): `vm --tb 31.9 --copy "weeks=5,months=12,years=3,archive"` gives `primary` 23.0, `copy1` 23.8 / 28.9 (the same as the archive example above), and `total vault_tb=46.7 archive_tb=28.9`. `nas --tb 50 --copy "months=12,platform=aws"` gives `primary` 60.8, `copy1` 78.8 (`gfs_tb=13.5`), and `total vault_tb=139.5`. `cloud --platform azure --tb 31.9 --weeks 5 --months 12 --years 3 --copy "weeks=5,months=12,years=3,archive"` gives `primary` 37.5, `copy1` 23.8 / 28.9, and `total vault_tb=61.2 archive_tb=28.9` (37.48 + 23.77, rounded after summing). The primary line keeps the `cloud` keys: `target=primary platform=azure vault_tb=37.5`. `vm --repo hardened --tb 31.9 --copy "weeks=5,months=12,years=3,archive"` gives `target=primary repo=hardened local_tb=33.4 workspace_tb=10.9`, `copy1` 23.8 / 28.9, and `total vault_tb=23.8 archive_tb=28.9`.

## Cloud to Vault Archive
A `cloud` copy with `archive` models a VBR backup copy job that reads the appliance's vault and writes to a SOBR of an Azure-edition Vault plus Vault Archive. Mention these prerequisites when archive matters:
- VBR 13.1 with the 13.1 VB for Azure / VB for AWS plug-ins.
- The appliance's vault added to VBR as an external repository.
- Encryption enabled on the backup copy job and on the archive tier.
- The Vault performance tier must be the Azure edition, so EC2 backups are copied cross-cloud. The CLI rejects archive with `platform=aws`.

## Where things are in a `--raw` response
`--raw` prints about 8 KB (VM), 4 KB (NAS) or 2 KB (cloud). Pull out only these paths:

| Workload | Path | Meaning |
|---|---|---|
| VM | `data.totalStorageTB` | `vault_tb` |
| VM | `data.repoCompute.compute.volumes[]` | where `diskPurpose`=4: archive, 13: capacity tier, 3: performance tier (Vault), 2: block repository (hardened). `diskGB` is in GB (÷1024 for TB). |
| VM | `data.workspaceGB` | `workspace_tb` (hardened), in GB |
| VM | `data.performanceTierImmutabilityTaxGB` | overhead, in GB |
| VM | `data.capacityTierImmutabilityTaxGB` | SOBR capacity tier overhead, in GB |
| VM | `data.transactions.{performance,capacity,archive}TierTransactions.{first,final}MonthTransactions` | thousands of PUTs |
| VM | `data.restorePoints[]` | `pointType`, `day`, `backupCapacity` (TB), `isFull`, `isGFS`, `isImmutable`, `flags` |
| NAS | `data.primaryRepo.objectCapacityTB.objCapacity{Month1,Final}TB` | `vault_tb_m1` and `vault_tb` |
| NAS | `data.primaryRepo.arraySizing` | `incrementTB`, `blockgenOverheadTB`, `weeklyTB`/`monthlyTB`/`yearlyTB` (per point), `capacityGfsTB` |
| NAS | `data.helper.projectedSourceDataTB` | source size after growth |
| NAS | `data.proxy`, `cacheRepo`, `repoGtw`, `proxySizing` | compute sizing only, not storage |
| cloud | `data.vmResults.objectRes.capacityTB` | `vault_tb` |

Errors come back as `{success:false, messages:[...]}` or as `errors{field:[msg]}` with HTTP 400. The CLI flattens both to one line.

## Units: TB vs TiB
- **Vault is purchased and metered in TiB.** Quotes and results should be in TiB.
- **The calculator is binary (×1024) throughout but labels it "TB",** so its figures are TiB. Storage scales in proportion to `--tb`: 10 → 100 gives VM 7.4 → 74.5 and NAS 14.8 → 148.5. The output is therefore in the same unit as the input.
- **The CLI's input defaults to TiB.** `--source-unit tb` divides by 1.0995 (2^40 / 10^12) before sizing. For example, `--tb 35.07 --source-unit tb` is 31.9 TiB and gives `vault_tb=23.8` TiB.
- **Where source figures come from:**
  - TiB (labelled "TB"): VBR, Veeam ONE, Windows. Use the default.
  - Decimal TB: NAS arrays, storage vendors, most cloud consoles, drive capacities. Use `--source-unit tb`.
- **Getting this wrong** by passing a decimal-TB figure as TiB overstates the quote by about 10%.
- **Absolute counts** (PUTs, throughput, compute) also assume binary bytes, so they're correct once the input is in TiB.

### Source size from RVTools
Only when the user brings RVTools data (an export, or figures they say come from it). Never suggest RVTools unprompted.

**The rule, per VM** (a VMware VM; VBR reads close to guest-used capacity, not provisioned capacity):
- VBR reads close to guest-used capacity, skipping unallocated thin space ([Changed Block Tracking](https://helpcenter.veeam.com/docs/vbr/userguide/changed_block_tracking.html?ver=13)), so vPartition (guest-used) is the input. vPartition used capacity is `Consumed MiB`, or `Capacity MiB − Free MiB` where Consumed is blank. Skip rows with neither value (a blank `Free MiB` and no Consumed): RVTools leaves it empty when there is no VMware Tools data.
- A VM with **no** vPartition rows counts its vDisk `Capacity MiB` (provisioned). Never count a VM both ways.
- Exclude templates and SRM placeholders.
- The total in MiB ÷ 1024² is TiB. Pass it as `--tb`, with **no** `--source-unit tb`: the columns are binary, and older exports label the same columns `MB`.

**How:**
- With the `.xlsx` and a code tool, total it with a script, then show vPartition used MiB, vDisk-only MiB, VM counts, exclusions and the TiB result before sizing. A sketch (sheet and column names as RVTools exports them; adapt if the export differs):
  ```python
  import pandas as pd
  x = pd.read_excel("export.xlsx", sheet_name=None)
  part, disk = x["vPartition"], x["vDisk"]
  def live(d):  # drop templates and SRM placeholders (columns if present)
      for c in ("Template", "SRM Placeholder"):
          if c in d: d = d[d[c] != True]
      return d
  part, disk = live(part), live(disk)
  usable = part[part["Consumed MiB"].notna() | part["Free MiB"].notna()]
  used = usable["Consumed MiB"].fillna(usable["Capacity MiB"] - usable["Free MiB"])
  fallback = disk[~disk["VM"].isin(usable["VM"])]  # no usable vPartition rows
  used_mib, disk_mib = used.sum(), fallback["Capacity MiB"].sum()
  print(f"vPartition used MiB {used_mib:,.0f} ({usable['VM'].nunique()} VMs); "
        f"vDisk-only MiB {disk_mib:,.0f} ({fallback['VM'].nunique()} VMs); "
        f"skipped rows {len(part) - len(usable)}; "
        f"TiB {(used_mib + disk_mib) / 1024**2:.2f}")
  ```
  A VM whose vPartition rows all have a blank `Free MiB` has no usable rows, so it falls back to vDisk (provisioned) too; a VM with some usable rows counts those only.
- Otherwise, ask the user for the two totals, naming the exact sheets and columns: vPartition `Consumed MiB` (or `Capacity MiB − Free MiB`), and vDisk `Capacity MiB` for VMs with no vPartition rows.

**Caveats** (the figure is an estimate):
- *Under-counts:* deleted blocks on non-NTFS guests (VBR's deleted-file-block exclusion is NTFS-only: [Deleted File Blocks](https://helpcenter.veeam.com/docs/vbr/userguide/dirty_blocks.html?ver=13)), Linux swap (swap exclusion is NTFS-only: [Swap Files](https://helpcenter.veeam.com/docs/vbr/userguide/swap_files.html?ver=13)), and disks with no guest volume on a VM that has volumes on other disks.
- *Over-counts:* VMs without Tools fall back to provisioned capacity, and disks VBR skips (independent disks, physical-mode RDMs, in-guest iSCSI: [System Requirements](https://helpcenter.veeam.com/docs/vbr/userguide/platform_support_vm.html?ver=13)).
- A per-disk refinement is possible: vPartition `Disk Key` maps partitions to vDisk rows, which catches unmapped disks and drops the disks VBR skips.

**Better source:** if VBR already backs these VMs up, use a full restore point's **Data size** in Backup Properties. Not the job session's `Processed` counter, which is provisioned size ([Viewing Job Session Results](https://helpcenter.veeam.com/docs/vbr/userguide/session_results.html?ver=13); Data size: [Viewing Backup Properties](https://helpcenter.veeam.com/docs/vbr/userguide/view_backup_properties.html?ver=13)).

**Sources:** RVTools documentation ([Dell](https://www.dell.com/en-us/shop/vmware/sl/rvtools), PDF at https://downloads.dell.com/RVTools/Rvtools.pdf); VBR user guide (helpcenter.veeam.com, build 13.2): [Changed Block Tracking](https://helpcenter.veeam.com/docs/vbr/userguide/changed_block_tracking.html?ver=13), [Deleted File Blocks](https://helpcenter.veeam.com/docs/vbr/userguide/dirty_blocks.html?ver=13), [Swap Files](https://helpcenter.veeam.com/docs/vbr/userguide/swap_files.html?ver=13), [System Requirements: VMware vSphere](https://helpcenter.veeam.com/docs/vbr/userguide/platform_support_vm.html?ver=13), [Viewing Job Session Results](https://helpcenter.veeam.com/docs/vbr/userguide/session_results.html?ver=13), [Viewing Backup Properties](https://helpcenter.veeam.com/docs/vbr/userguide/view_backup_properties.html?ver=13).

## Known limits
- **NAS has no Vault Archive option.** The API's NAS "archive copy" sizes a disk repository, not Vault Archive, so the CLI doesn't expose it.
- **`--sources` (NAS) only changes compute sizing**, such as proxy tasks. Storage and PUTs are the same either way.
- **The public API has no copy mode.** `--copy` sizes each backup copy job target as its own independent run (see Backup copy jobs). Copies are assumed to run daily (immediate mode or daily periodic).
- **The CLI sizes Vault, plus a local hardened repository as a `vm` primary, on its own or as the performance tier of a SOBR with a Vault capacity tier.** Other repository types, such as other on-prem block storage, a capacity tier that isn't Vault or Azure Blob, are out of scope. Use the web calculator for those. A hardened primary can take Vault copies with `--copy`; copies are always Vault.
- **`cloud` sizes one block generation, even with GFS.** VB for Azure and VB for AWS start a dedicated block generation for each type of backup schedule (daily, weekly, monthly, yearly) ([Azure: Block Generation](https://helpcenter.veeam.com/docs/vbr/userguide/azure_block_generation.html), [AWS: Block Generation](https://helpcenter.veeam.com/docs/vbr/userguide/aws_block_generation.html)), while `/PublicCloud` adds a single one. So with GFS on, `cloud` may undercount the immutability overhead.
- **Verified against the web UI on 2026-11-16:** VM, 31.9 TB with 5W/12M/3Y and archive → 23.8 / 28.9 TB. NAS, 818.55 TB with 180d, 4W/12M/5Y, 90-day immutability and 15.87% growth over 5 years → 2,195.7 TB (the CLI's `year=5` line with `--forecast-years 5`).
