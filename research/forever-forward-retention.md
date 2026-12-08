# How many restore points does a VBR job writing straight to Vault keep for an N-day policy?

Research for issue #75 (map: #74). Sources are official Veeam Help Center pages only:
- the `veeam-kb` index for VBR 13.2 (build 13.2.0.193);
- the pre-13.2 v13 pages in `comnam90/veeam-docs-vbr-dump` (`docs/<topic>.md`);
- the live page, fetched with `curl -sL '<url>?ver=13'` and stripped of tags on 2026-12-08.

Every sentence quoted below was found on the live page. Where the pre-13.2 dump differs, both versions are given.

## Answer

The claim holds. Restore points are retired one per day. When a VBR backup job or backup copy job writes directly to object storage (Vault included) and GFS is off, VBR builds a **forever forward incremental** chain. It ignores the scheduled synthetic full, even though that checkbox is on by default. It then retires the oldest point each day by merging it into the full. A daily job therefore keeps **N + 1 points** for an N-day policy, not whole weeks.

The calculator's whole-weeks layout (35 for 30 days) models a chain with a weekly full. A direct-to-object-storage job without GFS doesn't create one.

Retention isn't the only thing that keeps data, though. On Vault, immutability is mandatory, with a minimum of 30 days, and VBR adds a 10-day block generation on top. The docs give the "actual retention" of the data as max(job retention, immutability) + block generation. Superseded blocks can therefore stay for up to 10 days longer than retention alone would keep them.

| Policy (no GFS, daily job) | Calculator today (whole weeks) | Points kept by retention (N + 1) | Days the data can be held on Vault (max(N, 30) + 10) |
|---|---|---|---|
| 30 days | 35 | 31 | 40 |
| 45 days | 49 | 46 | 55 |
| 60 days | 63 | 61 | 70 |
| 90 days | 91 | 91 | 100 |
| 180 days | 182 | 181 | 190 |

- **The points column** is backed directly by the docs (the forever forward incremental example and the N + 1 rule below). The 90-day row matches only by coincidence: 13 weeks is 91 days, and so is N + 1.
- **The days column is an upper bound on how long blocks live, not a count of restore points.** The docs don't say whether points that have been merged away stay listed or count as restore points during that tail (see Open questions).
- **Both columns assume** the default immutability mode on Vault ("For the entire duration of their retention policy"), one job run per day, no scheduled active fulls, and the 10-day block generation that the docs list for Vault.

## Findings

### 1. A job that writes directly to object storage is forever forward incremental, and synthetic fulls come only from GFS

- [General Considerations and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/general_limitations.html) (13.2; the same text is in the pre-13.2 dump, `general_limitations.md`, and in [Direct Backup to Object Storage Considerations and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/direct_backup_to_object_storage_limitations.html)):
  > "By default, Veeam Backup & Replication uses the forever forward incremental method to back up directly to object storage repositories. If you want to create a new full backup, enable the long-term retention policy (GFS). In this case, Veeam Backup & Replication will create synthetic full backups and, therefore, will produce a forward incremental backup chain."

  The same page says an active full is still possible, manually or on a schedule: "Note that this method will significantly increase object storage space consumption."
- [Backup Settings (VMware backup job)](https://helpcenter.veeam.com/docs/vbr/userguide/backup_job_advanced_backup_vm.html) (13.2, page dated 2026-12-03):
  > "If the backup job is targeted at an object storage repository, Veeam Backup & Replication will create synthetic full backups only as part of the GFS retention policy."

  The same page says the synthetic full checkbox is selected by default, and that clearing both full-backup checkboxes gives "a forever forward incremental backup chain".
  - The pre-13.2 dump (`backup_job_advanced_backup_vm.md`, `backup_job_advanced_backup_hv.md`, `synthetic_full_backup.md`) words this differently but means the same: "Synthetic full backups cannot be created independently for backup jobs targeted at object storage. To include synthetic full backups in the backup process, you must enable the GFS policy."
  - The pre-13.2 dump's Veeam Agent job pages go further (`agent_job_advanced_backup.md`): "Synthetic full backup is not available for backup jobs targeted at an object storage repository."
- **Answer to "does VBR schedule or force fulls there?"**
  - Without GFS: no synthetic fulls at all. Active fulls happen only if the user schedules or runs them.
  - With GFS: VBR creates synthetic fulls, and the chain becomes forward incremental. The pre-13.2 `gfs_retention_policy.md` says: "If you enable the GFS retention policy but do not schedule active full backups, or the active full backup does not match the GFS policy, Veeam Backup & Replication will generate a synthetic full backup and assign a GFS flag to it."

### 2. Short-term retention on a forever forward incremental chain works per restore point

- [Forever Forward Incremental Backup Retention Policy](https://helpcenter.veeam.com/docs/vbr/userguide/retention_forever_incremental.html) (13.2; the same text is in the dump): when retention is exceeded, VBR "injects data blocks from the first incremental backup file in the chain into the full backup file. As a result, the full backup file 'moves' one step forward in the backup chain", and the first incremental "is removed from the backup chain as redundant".
  - Its worked example uses a daily job with 6-day retention. It ends with "a chain of a full backup file as of Monday and six incremental backup files Tuesday through Sunday". That is 7 points for 6 days.
- [Short-Term Retention Policy](https://helpcenter.veeam.com/docs/vbr/userguide/retention_policy.html) (13.2; the same text is in the dump):
  - "Veeam Backup & Replication keeps the restore points for the N + 1 days, where N is the number of days you specify in the job settings."
  - "When determining whether the number of allowed days is exceeded, Veeam Backup & Replication also counts days when the backup job did not create any backups."
  - "The minimum number of retained restore points is 3." This doesn't matter for N ≥ 30.
  - In v13, retention is in days only: "In version 13, this option is deprecated", meaning retention by restore points.
- **Contrast with forward incremental**, which is what you get with GFS or scheduled fulls. [Forward Incremental Backup Retention Policy](https://helpcenter.veeam.com/docs/vbr/userguide/retention_incremental.html): "on some days, there will be more restore points on disk than specified by retention policy settings. Veeam Backup & Replication will remove the full backup chain only after the last incremental backup file in the chain becomes outdated." That whole-chain behaviour is the shape the calculator models.

### 3. Synthetic fulls and merges on object storage reuse existing blocks (13.2 only)

- [Object Storage Repositories, Block Reuse](https://helpcenter.veeam.com/docs/vbr/userguide/object_storage_repository.html) (13.2):
  > "Block reuse applies to synthetic full backups, backup file merges, and backups of clustered disks created by Veeam Agent for Microsoft Windows. Active full backups and incremental backups do not reuse existing blocks."
- This section isn't in the pre-13.2 dump's `object_storage_repository.md`. The docs don't quantify what a block-reused synthetic full or merge physically adds. The sentence implies it adds mostly metadata, and an active full adds a whole new full.

### 4. A backup copy job behaves the same way

- [Short-Term Retention Policy (backup copy)](https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_simple_retention.html) (13.2; the same text is in the dump):
  - "Veeam Backup & Replication applies the forever forward incremental retention policy to remove restore points and maintain the desired number of restore points."
  - "Veeam Backup & Replication keeps restore points for the N + 1 days".
  - "If you do not enable the GFS retention, the regular backup copy cycles will create only incremental backups."
  - With GFS, "Veeam Backup & Replication applies the forward-incremental retention policy to the backup copy chain" and "The backup copy chain will contain more restore points than you have specified in the short-term retention policy."
- This page describes backup copy jobs in general. It doesn't single out object storage targets, and nothing found makes an object storage target an exception. A backup copy job with no GFS is therefore N + 1 points, the same as a primary job.

### 5. What keeps data past retention: immutability and block generation

- **Vault immutability is mandatory, with a minimum of 30 days.** [Veeam Data Cloud Vault Considerations and Limitations](https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html) (13.2): "The default and minimum immutability period is 30 days for Veeam Data Cloud Vault and 180 days for Veeam Data Cloud Vault Archive. You cannot disable immutability, set a shorter period, or remove data during this period."
  - The pre-13.2 dump says "enabled for 30 days" without the word minimum.
  - The 13.2 page adds that the minimum doesn't apply to vaults created before build 13.1.0.41.
- **Actual retention.** [How Immutability Works](https://helpcenter.veeam.com/docs/vbr/userguide/hiw_immutability_os.html) (13.2; the same text is in the dump) covers the mode "For the entire duration of their retention policy":
  - "If the job retention exceeds the minimum immutability period, the actual retention is counted as job retention policy + Block Generation period."
  - "If the minimum immutability period exceeds the job retention period, the actual retention is counted as the minimum immutability period + Block Generation period."
  - Its example: "Job retention: 13 days … Block Generation: 10 days. Actual retention: 23 days."
  - It also says "The restore points with immutable data are visible in the Veeam Backup & Replication UI for the whole period of their immutability protection."
- **Block generation.** [Block Generation](https://helpcenter.veeam.com/docs/vbr/userguide/object_storage_block_generation.html) (13.2; the same text is in the dump):
  - The period is "30 days — for Amazon S3 object storage, IBM Cloud object storage, Google Cloud object storage and for 11:11 Cloud object storage" and "10 days — for all other types of object storage repositories". Vault isn't in the 30-day list.
  - Blocks within one generation share an expiry date. VBR "extends the immutability period for every data block of every backup file in the whole backup chain, even in an inactive part", but "will not extend immutability for the data blocks that are not used in any existing backup files".
  - So a block that is merged away or superseded can outlive retention by up to one block-generation period. The extra data is up to about 10 days of increments on Vault, not a whole extra full.
- **The deletion schedule.** [Background Checkpoint Removal Job](https://helpcenter.veeam.com/docs/vbr/userguide/checkpoint_removal_job.html) describes the asynchronous removal of outdated checkpoints at the job's request. It gives no figure for how long removal is delayed, and nothing found says it keeps extra restore points.

## Open questions (docs silent or ambiguous)

1. **Do merged-away points stay listed or count during the immutability tail?** "Visible in the UI for the whole period of their immutability protection" suggests restore points stay listed until their blocks' immutability expires. But on a forever forward incremental chain, a merged increment's still-live blocks belong to the full, so the docs don't make clear what remains to list. A UI or lab check would settle it.
2. **What does a block-reused merge or synthetic full physically add?** The docs give no figure.
3. **What is the block generation on an AWS-edition Vault?** The 13.2 Block Generation page places Vault under "all other types", which means 10 days. The calculator uses 30 for AWS. The only AWS-specific hint is [Vault Considerations and Limitations](https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html): "[For AWS editions of Veeam Data Cloud Vault with Veeam Backup & Replication earlier than version 13.1] You must select Infrequent Access as the Amazon S3 storage class when adding a storage vault as an object storage repository". That suggests such vaults are added as Amazon S3 repositories, which have a 30-day block generation. This isn't confirmed for 13.1 and later.
4. **What happens in the "For the minimum immutability period only" mode when N > immutability?** The docs say "The backup job retention will be ignored" for immutability, but they don't spell out the resulting actual retention when job retention is longer. Retention should still keep at least N + 1 points.
5. **What about more than one run per day?** Retention is in days ("keeps the restore points created during the last N days"), so a job that runs several times a day keeps more than N + 1 points. The table assumes one run per day.
6. **What does GFS on object storage do to the point count?** With GFS the chain is forward incremental, and the docs only say it holds "more restore points than you have specified". They give no formula, so whole-chain retention (closer to the calculator's shape) may apply there.

## Implications for the map (#74)

- The whole-weeks layout is right only for chains that have fulls: GFS on, or scheduled active fulls. For a no-GFS job or copy writing to Vault, the documented count is N + 1.
- If this turns into an input mapping, two things need checking first:
  - The calculator already reports immutability overhead separately, and the up-to-10-day block-generation tail above may already be part of it. Check before changing the points sent, or the tail is counted twice.
  - `reference.md`'s "Vault holds 35" sentence describes the calculator, not VBR. Its wording is a doc fix for the spec issue, not part of this research.
