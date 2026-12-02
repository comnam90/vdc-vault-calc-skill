# VBR rules for a hardened repository primary and a hardened-repository SOBR with Vault

Research for issue #24 (map #21). It covers which VBR rules apply when a VM/Agent backup lands on a local **hardened repository**, either alone, with a backup copy job (BCJ) to Vault (topology A), or as the performance tier of a scale-out backup repository (SOBR) with a Vault capacity tier and Vault Archive (topology B).

## Sources and versions

- **Veeam Backup & Replication 13.2** (every VBR page below reports "Page content applies to build 13.2.0.193"). Each page was fetched once with `curl -sL '<url>?ver=13'`, tags stripped, and the quoted sentence grepped on 2026-12-02.
- **Veeam Data Cloud Vault user guide.** Unversioned. Pages dated 2026-10-07 (`vault_considerations`) and 2026-10-16 (`vault_editions`).
- **VBR PowerShell reference 13.2**, only for one default the user guide doesn't state.
- All sources are official helpcenter.veeam.com pages. No internal sources were used.

## Rule table

"vs CLI" compares with `vcalc.py schema` and SKILL.md's Rules section as of v0.2.1: **new** (no CLI equivalent), **same** (already enforced), **differs** (CLI rule conflicts or needs scoping).

| # | Rule | Value | vs CLI | Source |
|---|---|---|---|---|
| H1 | Hardened repository immutability range | 7 to 9999 days | new | [hardened_repository_add_console_repository](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_add_console_repository.html) |
| H2 | Hardened repository immutability default | 7 days (PowerShell reference; the user guide wizard pages state no default) | new | [Add-VBRBackupRepository](https://helpcenter.veeam.com/docs/vbr/powershell/add-vbrbackuprepository.html) |
| H3 | Immutability vs job retention | Immutability overrides retention: files are kept until the later of the two | new (local figure) | [hardened_repository_immutability](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html) |
| H4 | Immutability vs GFS | Two modes: Classic (GFS fulls immutable for their whole GFS lifetime) or Minimum (GFS fulls immutable for the repository period only). Never less than the repository period | new | [hardened_repository_immutability](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html) |
| H5 | Backup method on a hardened repository | Forward incremental with active or synthetic fulls only; no reverse or forever forward incremental | new | [hardened_repository_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_limitations.html) |
| H6 | BCJ *targeting* a hardened repository | Needs GFS to get immutability (not relevant to a BCJ *from* a hardened repository) | n/a | [hardened_repository_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_limitations.html) |
| C1 | Vault capacity extent immutability | Default and minimum 30 days, maximum 999; can't be disabled | same (`--immut>=30`) | [data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html) |
| C2 | Vault capacity extent encryption | Capacity tier encryption required (job-level encryption is not) | new (not a sizing input) | [data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html), [new_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier.html) |
| C3 | Capacity tier policies | Copy, move, or both combined; all allowed with a hardened performance tier and a Vault capacity tier | new | [new_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier.html), [capacity_tier_copy](https://helpcenter.veeam.com/docs/vbr/userguide/capacity_tier_copy.html) |
| C4 | Operational restore window (move policy) minimum | 0 days ("0 is an acceptable value") | new | [new_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier.html) |
| C5 | Operational restore window default | Not stated in VBR 13.2 docs (user guide or PowerShell) | open | [Add-VBRScaleOutBackupRepository](https://helpcenter.veeam.com/docs/vbr/powershell/add-vbrscaleoutbackuprepository.html) |
| C6 | Move policy with a hardened performance tier | Immutable files are copied, not moved, and deleted locally only when hardened immutability ends | new (local figure) | [hardened_repository_sobr](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_sobr.html) |
| C7 | Move policy with a hardened performance tier: GFS | GFS retention is ignored for hardened immutability; fulls are immutable for the repository period only | new | [hardened_repository_sobr](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_sobr.html) |
| C8 | Copy policy with an immutable capacity tier | Performance-tier files can't be deleted while their immutable capacity copies exist (applies even if the performance extent isn't immutable) | new (local figure) | [immutability_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_capacity_tier.html) |
| C9 | Capacity tier GFS immutability (13.2) | Repository setting: entire retention (GFS retention + block generation) or minimum period (+ block generation) | same as today's Vault model | [gfs_immutability_sobr](https://helpcenter.veeam.com/docs/vbr/userguide/gfs_immutability_sobr.html), [immutability_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_capacity_tier.html) |
| C10 | Forever forward incremental and the capacity tier | No inactive chains, so nothing offloads unless GFS is set | new (moot: H5 forbids it on a hardened repository) | [capacity_tier_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/capacity_tier_limitations.html) |
| A1 | Vault Archive source | Only from a performance or capacity tier backed by an **Azure-edition** Vault. With a hardened performance tier, a Vault capacity tier is required | differs (CLI checks `--platform azure` but has no "capacity tier present" condition) | [data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html), [vault_editions](https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html), [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html) |
| A2 | Archive policy when a capacity tier exists | Move only (no archive copy policy) | new (CLI has no copy option, so already consistent) | [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html), [archive_tier_policies](https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier_policies.html) |
| A3 | Vault Archive archive window (move) | Minimum 90 days, can't be reduced | same (`--archive-days>=90`) | [new_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html), [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html) |
| A4 | Vault Archive immutability | Default and minimum 180 days, maximum 999 | same (`--archive-immut>=180`) | [data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html), [veeam_data_cloud_vault_details_console](https://helpcenter.veeam.com/docs/vbr/userguide/veeam_data_cloud_vault_details_console.html) |
| A5 | Archive tier GFS immutability | GFS retention period, or the repository minimum if GFS retention is shorter | same | [gfs_immutability_sobr](https://helpcenter.veeam.com/docs/vbr/userguide/gfs_immutability_sobr.html) |
| A6 | What the archive tier holds | GFS full backups only; incrementals can't be stored there | same in spirit | [new_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html), [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html) |
| A7 | GFS threshold for archiving (weeks≥26 or months≥6 or years≥1) | Not restated in VBR 13.2 docs | unconfirmed | none found |
| A8 | Vault Archive encryption | Archive tier encryption required | new (not a sizing input) | [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html) |
| E1 | Foundation vs Advanced for capacity and archive roles | No documented role difference; both may be a capacity extent. Archive needs an Azure edition of either | new (negative finding) | [vault_editions](https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html), [vault_considerations](https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html) |
| B1 | BCJ from a hardened repository to Vault | No source-specific rule found. Vault's own rules apply: 30–999 days immutability, job encryption required, unencrypted backups can't be moved or copied to Vault | same | [data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html) |

## Answers

### 1. Hardened repository: immutability minimum, default, retention and GFS

- **Range 7–9999 days.** "You must select a value between 7 and 9999 days." ([console wizard](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_add_console_repository.html); the [web UI wizard](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_add_web_repository.html) says the same.) [How Immutability Works](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html) restates it as "minimum 7 days, maximum — 9999".
- **Default 7 days.** Neither wizard page gives a default. The PowerShell reference does: `ImmutabilityPeriod` "Permitted value: 7 to 9999. Default: 7." ([Add-VBRBackupRepository](https://helpcenter.veeam.com/docs/vbr/powershell/add-vbrbackuprepository.html))
- **How the period runs.** The active chain stays immutable until the date of the last restore point plus the immutability period, and that is extended for the whole active chain on each new point. Inactive chains are not extended. ([How Immutability Works](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html))
- **Retention.** "An immutability retention overrides a job retention": files past retention are deleted only when immutability expires. (same page)
- **GFS.** Two modes, set on the repository:
  - *Classic*: GFS fulls are immutable for "the GFS backup file lifetime or the immutability period of the backup repository, whichever is longer".
  - *Minimum*: all files, GFS included, are immutable only for the repository period.
  - In both: "the immutability period cannot be less than the immutability period specified in the repository settings."
  - Source: [How Immutability Works](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_immutability.html), section *Immutability Modes for Backups with GFS Retention Policy*. The PowerShell `ImmutabilityMode` parameter names the same two values; its default isn't stated.
- **Backup method.** "use only a forward incremental backup method with enabled active full backup or synthetic full backup … you cannot select a reverse or a forever forward incremental backup method." ([Requirements and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_limitations.html)) The local figure must therefore always assume periodic fulls.
- Not new to the CLI but relevant: the "To use the immutability feature for backup copy jobs, enable the GFS retention policy" sentence on the same page is about a BCJ whose **target** is a hardened repository. It doesn't apply to topology A, where the hardened repository is the source.

### 2. SOBR: hardened performance tier + Vault capacity tier

**Vault capacity tier immutability.** The Vault rule doesn't change by role. "The default and minimum immutability period is 30 days for Veeam Data Cloud Vault and 180 days for Veeam Data Cloud Vault Archive. … You can increase the immutability period up to 999 days". ([data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html)) Vaults created before build 13.1.0.41 keep a shorter period if they had one (same page). The capacity-tier note on the same page: "Job-level encryption is not required if you use Veeam Data Cloud Vault as a capacity extent. However, you must enable the capacity tier encryption".

From 13.2, capacity-tier immutability follows the Vault repository's mode: for the entire retention (GFS retention + block generation) or the minimum period only (+ block generation). ([immutability_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_capacity_tier.html), [GFS Backups Immutability Period](https://helpcenter.veeam.com/docs/vbr/userguide/gfs_immutability_sobr.html), [Vault repository settings](https://helpcenter.veeam.com/docs/vbr/userguide/veeam_data_cloud_details.html))

**Operational restore window.**
- Minimum 0: "Consider that "0" is an acceptable value, which you can specify to offload inactive backup chains on the same day they are created." ([new_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier.html), same sentence on [new_capacity_tier_web](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier_web.html))
- **Default: not documented.** Neither the console nor the web UI step states it, and the PowerShell `OperationalRestorePeriod` parameter gives no default ([Add-VBRScaleOutBackupRepository](https://helpcenter.veeam.com/docs/vbr/powershell/add-vbrscaleoutbackuprepository.html)). The CLI default must come from the calculator's own default instead.
- The window applies to **inactive** chains only. The move moves blocks of inactive chains ([capacity_tier_move](https://helpcenter.veeam.com/docs/vbr/userguide/capacity_tier_move.html)).

**Copy and move are both supported with Vault.** The capacity tier step offers "Copy backups to object storage as soon as they are created" and "Move backups to object storage as they age out of the operational restore window", and "You can combine both" ([new_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_capacity_tier.html)). Vault is a listed capacity extent type ([capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/capacity_tier.html)). No page restricts either policy for Vault.

**What a hardened performance tier changes** ([hardened_repository_sobr](https://helpcenter.veeam.com/docs/vbr/userguide/hardened_repository_sobr.html)):
- Move: "You will not be able to move immutable backup files, because they cannot be deleted from the performance extent. Veeam Backup & Replication will copy such backup files to the capacity tier. When the immutability time period is over, Veeam Backup & Replication will delete these files from the performance extent."
- Move and GFS: with the move policy, "Veeam Backup & Replication ignores the GFS retention policy. The immutability time period for full backup files equals the period specified in the setting of a hardened repository." So in topology B with move, the Classic GFS mode (H4) doesn't apply locally.
- "Mutable and immutable extents must not be mixed within one scale-out backup repository." (Out of scope for the map: it has one performance extent.)

**What the copy policy changes** ([immutability_capacity_tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_capacity_tier.html), section *Immutability in Copy Mode*): "Veeam Backup & Replication does not delete backup files from the performance extent while their immutable copies exist in the capacity extent. This also applies when the performance extent is not immutable." Files are removed locally only "after the immutability period of their copies in the capacity extent expires".

**Scope warning.** The Scenarios 1–3 on [immutability_performance_tier](https://helpcenter.veeam.com/docs/vbr/userguide/immutability_performance_tier.html) (including the 17-day move example and "operational restore window + 3 days" for archive) sit under the heading "Immutability Period for Direct Backup Object Storage Repositories Added as Performance Extents". They don't govern a hardened performance tier. Scenario 2 (copy) is the exception, because it repeats the capacity-tier rule above.

### 3. Archive tier when the performance tier isn't Vault

**A Vault capacity tier is required, and it must be an Azure edition.** The pages contradict each other, and the specific Vault pages win:
- [archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier.html) lists direct transfer from a performance tier of "direct attached storage (… Hardened Repository)" to "all supported types of object storage repositories", which include Vault Archive. But the same page adds "You cannot transfer data from other object storage providers to Veeam Data Cloud Vault Archive."
- [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html): "Direct data transfer to Veeam Data Cloud Vault Archive is supported only if the performance tier consists of Veeam Data Cloud Vault."
- [data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html): "You can use Veeam Data Cloud Vault Archive as an archive extent only if the source performance or capacity tier consists of Veeam Data Cloud Vault."
- [vault_editions](https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html) and [vault_considerations](https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html): "supported only from a performance tier or capacity tier extent backed by the Azure edition of Veeam Data Cloud Vault."
- **Conclusion:** hardened performance tier → Vault Archive directly is not supported. Topology B with archive needs an Azure-edition Vault capacity tier, so the CLI's existing "Vault Archive needs `--platform azure`" check carries over to the capacity tier's platform.

**Move only, so the 90-day minimum always applies.**
- "Veeam Backup & Replication supports the copy archive policy only for direct data transfer from the performance tier to the archive tier. If you archive data from the capacity tier, only the move policy is supported." ([limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html); also [archive_tier_policies](https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier_policies.html) and [archive_data_transfer](https://helpcenter.veeam.com/docs/vbr/userguide/archive_data_transfer.html))
- "If you use Veeam Data Cloud Vault Archive as the archive tier extent and apply the move policy, the minimum archiving period is set to 90 days. You cannot reduce this period." ([new_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html), same on [limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html))
- With a capacity tier in either policy, files reach archive from the capacity tier: copy leaves the local original and moves the capacity copy; move moves the capacity file ([archive_data_transfer](https://helpcenter.veeam.com/docs/vbr/userguide/archive_data_transfer.html)).

**Immutability 180 days minimum.** "The default and minimum immutability period is 180 days. … The maximum immutability period is 999 days." ([Vault Archive settings](https://helpcenter.veeam.com/docs/vbr/userguide/veeam_data_cloud_vault_details_console.html)) Archive GFS immutability equals the GFS retention, or the repository minimum if shorter ([GFS Backups Immutability Period](https://helpcenter.veeam.com/docs/vbr/userguide/gfs_immutability_sobr.html)). The table on that page lists both "Performance Tier + Capacity Tier with Copy/Move Policy + Archive Tier" rows as "GFS retention period" for the archive tier.

**GFS needs.**
- Only GFS fulls are archived: "configure the archive policy for GFS full backups" ([new_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html)), and "Incremental backup files cannot be stored in the archive tier" ([limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html)).
- The CLI's threshold (weeks≥26 or months≥6 or years≥1) is **not restated** in the VBR 13.2 pages read. The closest wording is an optional storage setting, "Archive backups only if the remaining retention time is above minimal storage period" ([new_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html)), which defines no number. The threshold is consistent with the 180-day immutability minimum but has no cited sentence. It isn't specific to a hardened source either way.
- Encryption: "If you use Veeam Data Cloud Vault Archive as the archive tier extent, you must enable encryption for the archive tier." ([limitations_archive_tier](https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html))

### 4. Vault Foundation vs Advanced

No documented difference for capacity or archive roles. "The main differences between the Foundation and Advanced editions are georedundancy options, data read and restore limits, and how precisely you can specify where to keep your data." ([vault_editions](https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html)) VBR "supports integration with all Veeam Data Cloud Vault editions" ([vault_considerations](https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html)), and the capacity-tier pages name only "Veeam Data Cloud Vault" without an edition. The only edition constraint is A1: Vault Archive needs an **Azure** edition (Foundation or Advanced, Core or Non-Core) as its source. AWS has no Archive edition, and Advanced Non-Core is Azure-only (edition table on [vault_editions](https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html)).

### 5. BCJ from a hardened repository to Vault

No rule specific to a hardened-repository source was found. A copy to Vault follows Vault's own rules, which the CLI already enforces or which aren't sizing inputs ([data_cloud_limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html)):
- Immutability 30 to 999 days.
- "You must enable encryption for every job that you target to Veeam Data Cloud Vault."
- "You cannot move or copy unencrypted backups to Veeam Data Cloud Vault."

The copy's retention, GFS and immutability are its own, independent of the hardened source. That matches today's `--copy` model: topology A needs no new copy rules.

## Sizing consequences for the map (#21)

These matter more to the local figure than the minimums do:

1. **Local-only.** The local repository holds at least `max(retention, immutability)` of the active chain plus the previous chain until its immutability expires (H3). With Classic GFS mode, GFS fulls are immutable for their whole lifetime (H4). Periodic fulls are always on (H5).
2. **Topology B, copy policy.** Local files can't be deleted until their Vault copies' immutability expires (C8). So local retention is effectively at least the Vault capacity immutability (≥30 days, plus block generation under the 13.2 model), whatever the job retention.
3. **Topology B, move policy.** Immutable files are copied, then deleted locally only when hardened immutability ends (C6). An operational restore window shorter than the hardened immutability saves no local space. GFS retention is ignored for local immutability (C7).
4. **Topology B, archive.** Needs a Vault capacity tier (A1), and archiving is always a move from that tier, at ≥90 days (A2, A3).

## Open questions

- **Operational restore window default** (C5): not in the docs. Take it from the calculator's own default and record the live value.
- **Capacity-tier GFS immutability vs the archive move.** In 13.2 the capacity tier's "entire retention" mode makes GFS fulls immutable to GFS expiry + block generation, but the archive move at ≥90 days must delete them from the capacity tier. No page reconciles the two for a capacity-tier source. The performance-tier Scenario 3 (immutability capped at the archive window + 3 days) is scoped to object-storage performance extents and shouldn't be borrowed. Check the calculator's behaviour against the live API.
- **The GFS-for-archive threshold** (A7): no 13.2 sentence found. It may need a citation or a softer wording in the CLI.
- **Hardened `ImmutabilityMode` default** (Classic or Minimum): not stated in either the user guide or PowerShell reference.
