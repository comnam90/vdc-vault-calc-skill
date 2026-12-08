# Can VB for Azure SQL backups target Vault, and on what policy?

Research for issue #98 (map #97). Every finding below is **Veeam's documented behaviour (cited)**. None is a calculator measurement: the question is about product support, so no calculator requests were sent.

## Question

Can Veeam Backup for Microsoft Azure (the Veeam Plug-in for Microsoft Azure in VBR 13) write Azure SQL backups to Veeam Data Cloud Vault? If it can:
- which SQL flavours write to a repository;
- which Vault editions it can use;
- how immutability, block generation, retention and the backup chain work;
- whether VBR can run a backup copy job of these backups;
- which builds this applies to.

## Answer

- **Yes. An Azure SQL backup policy can write directly to a storage vault, and only an Azure edition one.** Azure SQL is one of the backup types the storage-vault page lists. VB for Azure integrates with the four Azure editions only: Foundation and Advanced, each Core or Non-Core. It doesn't integrate with any AWS edition or with Vault Archive.
- **Flavours.** Both Azure SQL Database (on a logical SQL Server) and Azure SQL Managed Instance always write to a repository. Neither is a snapshot- or PITR-only option. PITR appears only as the way an MI database is copied to a staging server before export.
  - SQL Server on an Azure VM is protected by a VM policy instead.
  - Arc-enabled SQL MI and SQL Server are not supported.
- **What lands in the repository.** Each session exports the database to a BACPAC file and stores it "in the native Veeam format".
  - The chain is forever forward incremental: one full, then incrementals.
  - There is no CBT for Azure SQL, so every session reads the whole database.
  - The docs give no figure for how large an incremental is.
- **Retention.**
  - There are four schedule types: Daily (several restore points a day, at chosen hours), Weekly, Monthly and Yearly.
  - Each schedule's retention is set in days or months, not as a number of restore points.
  - Harmonized scheduling keeps a less-frequent point by flagging an existing one (D/W/M/Y), rather than taking a new backup. That makes it GFS-like.
  - Each schedule picks its own repository.
- **Immutability.**
  - A storage vault can't have immutability turned off. Backups are immutable "for the entire duration of their retention policy".
  - On top of that, the appliance's block generation adds up to 10 days, and a separate generation runs for each schedule type.
  - The docs state no separate immutability minimum for appliance writes to a vault.
- **Archiving.** The appliance's own backup archiving needs a repository in the Azure Archive access tier. Azure Vault editions are Cool tier, and Vault Archive isn't offered to VB for Azure. So SQL archiving can't land in Vault.
- **Copies: not documented, so treat as unsupported.**
  - VBR's list of backup copy sources names Azure *VMs* only for VB for Azure.
  - The Azure backup copy page says copies work "only using Azure VM backup files".
  - So there is no documented way to copy Azure SQL backups to Vault, or to a SOBR of Vault + Vault Archive.
- **Version.** This applies to VBR 13.1 / 13.2 with the Azure plug-in (pages at builds 13.1.1.18 and 13.2.0.193). Builds before 13.1 used the standalone VB for Azure v8.x guide, which neither corpus holds, so the docs are silent there.

## Evidence

All sources are official helpcenter.veeam.com pages, read with `?ver=13`. Each quoted sentence was matched against the live page with curl on 2026-12-09.

### Vault as a target

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_vdc_vaults.html (build 13.2.0.193): "Veeam Data Cloud Vault storage is a folder in an immutable blob container in the Cool access tier where Veeam Backup for Microsoft Azure stores image-level backups of Azure VMs, backups of Azure SQL databases, …"
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_sql_schedule_daily.html: "In the Repository section, select a repository where the created backups will be stored." The repository list includes vaults added as described in "Adding Storage Vaults". The Weekly, Monthly and Yearly pages have the same step, so each schedule chooses its own repository.
- https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html: "Veeam Backup for Microsoft Azure supports integration with Azure Veeam Data Cloud Vault editions only." and "Azure editions of Veeam Data Cloud Vault are backed by the Cool tier of Azure Blob storage."
- https://helpcenter.veeam.com/docs/vdc/userguide/vault_integration.html: the integration table ticks VB for Azure for Foundation Core, Foundation Non-Core, Advanced Core and Advanced Non-Core (Azure), and crosses it for every AWS edition. Vault Archive has no row.
- https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html: "Within a scale-out backup repository, data transfer to Veeam Data Cloud Vault Archive is supported only from a performance tier or capacity tier extent backed by the Azure edition of Veeam Data Cloud Vault." In other words, Vault Archive is reached only through a VBR SOBR.

### Flavours

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_limitations.html#sql-backup (build 13.2.0.193):
  - "You can create SQL backup policies to protect only Azure SQL databases running on SQL Servers and databases located on SQL Managed Instances." It points SQL Server on Azure VM to a VM policy.
  - "Veeam Backup for Microsoft Azure does not support backup of databases hosted by Azure Arc-enabled SQL Managed Instances and SQL Servers on Azure Arc-enabled servers."
  - "it is recommended that you back up Azure SQL databases up to 16 TB in size for optimal reliability."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_how_sql_backup_works.html:
  - For MI, the staging copy is created "using point-in-time restore (PITR)". The staging server is optional.
  - Every session then "transfers the data to the target backup repository and stores it in the native Veeam format".
  - The docs describe no SQL mode that is snapshot-only.

### Backup chain and retention

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_backup_chain_sql.html: "Veeam Backup for Microsoft Azure implements the forever forward incremental backup method". It also says CBT "is not implemented for Azure SQL databases — during every incremental backup session, Veeam Backup for Microsoft Azure reads only the full Azure SQL database."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_sql_backup_retention.html: outdated points are merged into the full once a day, so the full "moves" forward.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_sql_backup_policy_schedule.html: Daily "will create restore points repeatedly throughout a day on specific days". Weekly runs once a day on chosen days, Monthly once a month and Yearly once a year.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_sql_schedule_daily.html: "specify the number of days (or months) for which you want to keep restore points in a backup chain."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_sql_harmonized_scheduling.html: the appliance "re-uses restore points created according to a more-frequent schedule … to achieve the desired retention for less-frequent schedules". Points carry the flags (Daily), (Weekly), (Monthly) and (Yearly).

### Immutability and block generation

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_vdc_console_settings.html: Veeam Backup & Replication "does not support adding storage vaults with immutability disabled". For that reason the check box "Make backups immutable for the entire duration of their retention policy" can't be cleared.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_immutability.html (build 13.2.0.193): it lists SQL among the immutable data types. "The immutability period is set based on the retention policy configured in the backup policy settings."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_block_generation.html:
  - "A generation is a period of up to 10 days that extends the retention period configured for backups in the immutable backup chain."
  - Appliances "initiate a dedicated generation for each type of the backup schedule configured in the … SQL backup policy settings".
  - *Inference:* these pages describe "a repository with immutability enabled" and don't name vaults. Applying the 10-day generation to vault targets is an inference from the vault being immutable.

### Archiving

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_sql_backup_archiving.html:
  - "Enable the archiving mechanism by selecting a repository of the Archive access tier that will store archived data."
  - It recommends keeping at least 180 days, because "the minimum storage duration of the Archive access tier is 180 days."
  - Vault storage is Cool tier (see above), so a vault can't be the archive repository. The docs don't say this directly.

### Backup copy

- https://helpcenter.veeam.com/docs/vbr/userguide/about_backup_copy.html (build 13.2.0.193):
  - For VB for Azure, the supported-source list has only "Backups of Microsoft Azure virtual machines created by Veeam Backup for Microsoft Azure". The text of the list itself, without the site navigation, has no Azure SQL item.
  - It adds: "You can copy such backups from external repositories but not to them."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_backup_copy_console.html (build 13.1.1.18): "Backup copy can be performed only using Azure VM backup files stored in standard repositories for which you have specified credentials of Microsoft Azure storage accounts."
- https://helpcenter.veeam.com/docs/vbr/userguide/external_repository.html (build 13.2.0.193):
  - Once connected, VBR can "copy, import and restore backups of cloud VMs from external repositories".
  - "You cannot use an external repository as a target for backup or backup copy jobs."
- https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html: from VBR 13.1, a storage vault can be added as an external repository "to copy backups created by Veeam Backup for Microsoft Azure and Veeam Backup for AWS". It doesn't name workload types. The VBR pages above limit Azure copies to VMs.
- **Pre-13.2 dump** (`comnam90/veeam-docs-vbr-dump`, `docs/about_backup_copy.md`, `product_version: "13.0.1.2067"`, last changed 2026-03-21): the same list names Azure VMs only.

## Still open

- **Builds before 13.1.** The standalone VB for Azure v8.x guide isn't in either corpus, so support for SQL-to-vault there is unconfirmed.
- **Incremental size.** The docs give no SQL change rate or BACPAC-to-Veeam-format ratio. Since there is no CBT, how big an incremental is depends on how the BACPAC export differs between sessions, which is undocumented.
- **Immutability minimum on vault targets.** No appliance-side minimum is documented. VBR's 30-day Vault minimum applies to VBR object storage repositories. Whether the appliance enforces any minimum is silent.
- **Adjacent finding for RDS (map #97).** At 13.2 the backup copy source list includes "Backups of Microsoft SQL Server DB instances created by Veeam Plug-In for AWS". That line is absent in the 13.0.1 dump. This bears on the map's open item about copying DB backups.
- **Adjacent finding for the map's Out of scope.** The vault page also lists "backups of Cosmos DB for PostgreSQL and Cosmos DB for MongoDB accounts, backups of databases hosted on Azure Database for PostgreSQL flexible servers" as stored in vaults. The map's Out of scope describes Cosmos DB as PITR-only, with no repository storage. The two may not agree.
