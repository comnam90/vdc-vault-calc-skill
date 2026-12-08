# Can VB for AWS RDS backups target Vault, and on what policy?

Research for issue #99, a child of map #97. It covers which Amazon RDS engines Veeam Backup for AWS (in VBR 13, the "Veeam Plug-in for AWS") writes to a backup repository, and whether that repository can be Veeam Data Cloud Vault. It also covers the immutability, retention and copy rules that apply.

Every finding is **cited VB for AWS / VBR behaviour**, from the official Help Center. Nothing here is calculator behaviour. `/PublicCloud`'s `Db*` inputs are ticket #100.

## Sources and versions

- **VBR 13 user guide, Workloads > Amazon Web Services.** Most pages report build 13.2.0.193 (updated 2026-11-16). A few report 13.1.1.18 (`aws_backup_chain_rds`, the RDS schedule pages).
- **Veeam Data Cloud user guide** (unversioned), for Vault editions.
- **VB for AWS 9.1** (archived, `helpcenter.veeam.com/archive/vbaws/9.1/`), for the older engine list.
- **Pre-13.2 VBR dump** (`comnam90/veeam-docs-vbr-dump`). It holds no `aws_*` pages, because the plug-in docs weren't in the VBR guide before 13.1. Its `about_backup_copy.md` was last captured at build 13.0.1.2067 (2026-03-20).
- Each quoted sentence was re-checked on 2026-12-09 with `curl -sL '<url>?ver=13'`, stripping the tags and grepping.

## Answer first

- **Repository capacity is used by only three engines: RDS for SQL Server, Oracle (19c, non-CDB) and PostgreSQL DB instances.** Every other engine is snapshot-only and puts nothing in a repository: MySQL, MariaDB, Db2, Aurora MySQL and Aurora PostgreSQL. Aurora goes through the RDS policy, but only as cloud-native snapshots.
- **Yes, these backups can target Vault.** The policy's image-level target can be "a backup repository or a storage vault". It must be the **AWS edition** of Vault, with the **S3 Standard-IA** storage class, as for EC2.
- **Immutability** works as it does for EC2. The lock is the policy retention plus block generation (up to 25 days). The appliance docs set no minimum.
- **Every RDS backup session writes a full backup.** There is no incremental chain, and each restore point is independent. Retention is set per schedule: daily (several runs a day possible), weekly, monthly and yearly. Each is kept for a number of days, months or years, and harmonized scheduling reuses one point across schedules. There is no VBR-style GFS flag.
- **VBR backup copy jobs can copy only the SQL Server backups.** PostgreSQL and Oracle RDS backups aren't listed as copyable. A copy uses the VM backup copy wizard, which offers GFS, in immediate copy mode only. The docs say nothing about sending these copies on to Vault Archive.
- **Version:** this is the VBR 13.2 user guide. VB for AWS 9.1 made image-level backups of PostgreSQL only. The docs don't say which build added SQL Server and Oracle.

## Evidence

### 1. Which engines are written to a repository

**Image-level backups cover three engines only.**
- The 13.2 limitations page says the plug-in "supports creating image-level backups for Microsoft SQL Server, Oracle (19c, non-CDB) and PostgreSQL DB instances only". It also says each SQL Server database "must not exceed 5 TiB". https://helpcenter.veeam.com/docs/vbr/userguide/aws_limitations.html#backup_rds
- The overview page says the same. It lists PostgreSQL 12 to 18 as the supported versions for image-level backups. https://helpcenter.veeam.com/docs/vbr/userguide/aws_overview_rds.html

**Snapshots cover more.** The plug-in can "Create cloud-native snapshots of RDS resources (DB instances and Amazon Aurora DB clusters)". https://helpcenter.veeam.com/docs/vbr/userguide/aws_overview_rds.html

**Aurora:**
- The policy's Resources step chooses "DB instances and Aurora DB clusters to back up", so Aurora uses the RDS policy path. https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_source_settings_rds.html
- The plug-in "does not support creating image-level backups for Aurora PostgreSQL clusters". https://helpcenter.veeam.com/docs/vbr/userguide/aws_limitations.html#backup_rds
- *Inferred:* Aurora MySQL is snapshot-only too. The image-level list names "DB instances" only, and no Aurora cluster type appears in it.

**MySQL, MariaDB and Db2** are never named for image-level backups. *Inferred:* they are snapshot-only, because the list says "only". The limitations page also excludes Db2 from cloud-native snapshots.

**What "image-level" means here.** It is a logical export of the databases, written to the repository in Veeam format. https://helpcenter.veeam.com/docs/vbr/userguide/aws_backup_hiw_rds.html
- **SQL Server:** an RDS native backup in a temporary S3 bucket.
- **Oracle:** a Data Pump dump file in a temporary S3 bucket.
- **PostgreSQL:** a worker instance dumps the databases.

*Inferred:* the source size to size from is therefore the database data, not the allocated RDS storage. The overview page agrees: "An image-level backup captures databases of the processed DB instances".

**Before 13.x:** VB for AWS 9.1 supported image-level backups of PostgreSQL 12 to 16 only. https://helpcenter.veeam.com/archive/vbaws/9.1/guide/overview_rds.html

### 2. Repository targets

**A storage vault is a valid target.** To enable image-level backups, you "select a either a backup repository or a storage vault" (verbatim, typo included). The list "shows only repositories of the S3 Standard or S3 Standard-IA storage classes". A vault target must have "the Read-Write status". https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_target_settings_backups_rds.html

**The vault must be S3 Standard-IA, the same rule as for EC2.** The plug-in "supports storing image-level backups only in storage vaults with the S3 Standard-IA storage class assigned". https://helpcenter.veeam.com/docs/vbr/userguide/aws_limitations.html (also on https://helpcenter.veeam.com/docs/vbr/userguide/aws_repositories_add_vault_console.html). The same pages exclude vaults in AWS China and GovCloud regions.

**Only an AWS-edition vault qualifies.** The plug-in's storage vault is "a folder created by Veeam Data Cloud in an Amazon S3 bucket managed by Veeam". https://helpcenter.veeam.com/docs/vbr/userguide/aws_repositories.html
- The AWS editions are Foundation Core, Foundation Non-Core and Advanced Core.
- There is no AWS Advanced Non-Core edition and no AWS Archive edition.
- Source: https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html

**The plug-in's own "archive" is not Vault Archive.**
- It copies backups to a customer S3 Glacier Flexible Retrieval or Glacier Deep Archive repository. https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_target_settings_backups_rds.html
- The plug-in "does not support creating archived backups for Microsoft SQL Server DB instances". https://helpcenter.veeam.com/docs/vbr/userguide/aws_limitations.html#backup_rds
- When archiving is on, the policy can no longer use the same schedule frequency for standard backups. https://helpcenter.veeam.com/docs/vbr/userguide/aws_backup_archiving_rds.html
- This changes which points stay in Vault, but no Vault Archive capacity is involved.

### 3. Immutability and block generation

**Immutability covers RDS.**
- The plug-in protects "EC2, RDS and VPC configuration data stored in backup repositories" with S3 Object Lock (compliance mode).
- "The immutability period is set based on the retention policy configured in the backup policy settings."
- Source: https://helpcenter.veeam.com/docs/vbr/userguide/aws_immutability.html

**A policy that targets an immutable repository** "must configure at least one schedule". https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_schedule_retention_rds.html

**No appliance-side minimum is documented.**
- Vault's 30-day minimum is stated for VBR repositories, not for appliance policies. https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html
- This is the same finding as `research/cloud-appliance-immutability.md` (issue #78), on branch `research/cloud-appliance-immutability`. Nothing on the RDS pages changes it.

**Block generation applies to RDS.**
- "A generation is a period of up to 25 days".
- "Backup appliances initiate a dedicated generation for each type of the backup schedule configured in the EC2 backup policy settings or in the RDS backup policy settings."
- Source: https://helpcenter.veeam.com/docs/vbr/userguide/aws_block_generation.html

> **Docs silent / inconsistent.** The block generation page describes chains of "a new incremental backup containing modified data blocks". The RDS chain pages say every session writes a full (§4). The docs don't say how the 25-day extension applies to a chain of fulls, or whether successive fulls share blocks in the repository. #100 can test what `/PublicCloud` assumes.

### 4. Backup chain, retention and restore-point counting

**Every session writes a full backup, and each one stands alone.**
- "The forever forward incremental backup method is not implemented for DB instances — during every backup session the backup appliance creates a full backup in the regular backup chain."
- "RDS backups act as independent restore points for backed-up DB instances."
- Sources: https://helpcenter.veeam.com/docs/vbr/userguide/aws_backup_chain_rds.html and https://helpcenter.veeam.com/docs/vbr/userguide/aws_retention_backup_rds.html

**Schedules.** There are four types:
- **Daily:** "the backup policy will create restore points repeatedly throughout a day on specific days".
- **Weekly:** once a day on specific days.
- **Monthly:** once a month on a specific day.
- **Yearly:** once a year on a specific day. This schedule applies to image-level backups only.
- Sources: https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_schedule_retention_rds.html and https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_yearly_rds.html

**Several backups a day.** The daily schedule picks hours for "cloud-native snapshots, snapshot replicas or image-level backups". Image-level backups can therefore run several times a day. Only snapshots can run more than once an hour. https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_daily_rds.html

**Retention is a time span.**
- Daily, weekly and monthly: "specify the number of days (or months) for which you want to keep restore points in a backup chain". Snapshots are kept by count instead.
- Yearly: kept for a number of years.
- Sources: https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_daily_rds.html, https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_weekly_rds.html, https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_monthly_rds.html and https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_yearly_rds.html

**Harmonized scheduling reuses points.**
- The appliance "re-uses restore points created according to a more-frequent schedule (daily or weekly) to achieve the desired retention for less-frequent schedules".
- It flags each point (D), (W) or (M). A point is removed only when it carries no flag whose retention is still running.
- So a weekly or monthly point is a daily full that is kept longer, not an extra full.
- The page's worked example uses snapshots. The docs don't say whether image-level backups are counted differently.
- Source: https://helpcenter.veeam.com/docs/vbr/userguide/aws_harmonized_scheduling_rds.html

**Selecting "On day" for a monthly or yearly schedule** means harmonization "cannot be guaranteed". The appliance may create a temporary extra restore point, which it removes within about 24 hours. https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_monthly_rds.html

**For sizing** (an inference from the above): the stored figure is roughly the number of distinct retained restore points × one full of the database data each. Several image-level runs a day multiply the daily count. There is no full-plus-incremental chain to model.

### 5. Backup copy jobs

**Only the SQL Server backups can be copied.** "About Backup Copy" lists "Backups of Microsoft SQL Server DB instances created by Veeam Plug-In for AWS", alongside EC2. It doesn't list Oracle or PostgreSQL RDS backups, and that list is how the page defines which backup types a copy job supports. https://helpcenter.veeam.com/docs/vbr/userguide/about_backup_copy.html

The 13.0.1.2067 capture of the same page in the dump lists EC2 only, so the SQL Server line was added in 13.1 or later. The dump holds no 13.1 pages (its newest build is 13.0.2.29), so it can't narrow this further.

**Source: an external repository.** The same page says "You can copy such backups from external repositories but not to them". "Veeam Data Cloud Vault for AWS" is an external repository type, registered from VBR 13.1 with no shared keys.
- https://helpcenter.veeam.com/docs/vbr/userguide/external_repository.html
- https://helpcenter.veeam.com/docs/vbr/wn/cloud_workload_protection.html

**Wizard: the VM / physical machine backup copy job.**
- Its "From backups" source "is only available for backup copy jobs that process backups of Amazon EC2 instances, Microsoft SQL Server DB instances, Microsoft Azure and Google Cloud". https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_vms.html
- **Immediate copy only.** The immediate copy mode lists "Backups of Microsoft SQL Server DB instances created by Veeam Plug-In for AWS". The periodic copy mode's list names EC2 but not the SQL Server DB instance backups. https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_modes.html
- The wizard's target step offers GFS ("Keep certain full backups longer for archival purposes"), with weekly, monthly and yearly fulls. https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_target.html
- *Inferred:* the target can be a Vault or a SOBR, as for any VM copy job. No page restricts the target for this source.

**Vault Archive: the docs are silent.**
- The archive tier's "Supported Types of Backup Files" list names neither appliance backups nor RDS backups. https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier.html
- Vault Archive accepts data only from a performance or capacity extent "backed by the Azure edition" of Vault. https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html
- So any path to Vault Archive is a cross-cloud copy, from an AWS-edition source vault to an Azure-edition SOBR, with GFS on. This is the same shape as EC2 in `research/vbcloud-vault-support.md` (issue #3). The docs don't confirm that RDS SQL Server copies can be archived.

### 6. Version

- **13.2.0.193:** the current user guide documents everything above.
- **VB for AWS 9.1:** image-level backups of PostgreSQL only (12 to 16).
- **VBR 13.1 What's New** lists Vault support for the AWS appliance. It doesn't mention RDS SQL Server or Oracle image-level backups, and neither do the 13.1 or 13.2 release notes.
  - https://helpcenter.veeam.com/docs/vbr/wn/cloud_workload_protection.html
  - https://helpcenter.veeam.com/rn/veeam_backup_13_2_release_notes.html
- **Not pinned:** the build that added SQL Server and Oracle image-level backups, and the build that added SQL Server copy support (13.1 or 13.2). The dump has no plug-in pages to tell.

## Still open

- **How block generation applies to an all-full chain**, and whether successive fulls share blocks in the repository (§3).
- **Whether image-level backups and snapshots are flagged and counted the same way** under harmonized scheduling (§4).
- **Whether VBR copies of RDS SQL Server backups can be archived** to Vault Archive (§5).
- **The build** that added SQL Server and Oracle image-level backups (§6).
- **`/PublicCloud`'s `Db*` behaviour** is ticket #100 and isn't covered here.
