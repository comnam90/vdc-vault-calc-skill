# Can VB for Azure Cosmos DB and PostgreSQL flexible server backups be sized for Vault?

Research for issue #104 (map #97). Findings are marked by whose behaviour they describe:
- **Cited** findings are Veeam's documented behaviour.
- **Measured** findings are the public calculator's behaviour.

Docs were read on helpcenter.veeam.com with `?ver=13`, and each quoted sentence was matched against the live page with curl on 2026-12-11. Calculator requests went to `https://calculator.veeam.com/vse/api` the same day, one at a time.

## Question

The Storage Vaults page lists three more workloads as stored in Vault:
- Cosmos DB for PostgreSQL;
- Cosmos DB for MongoDB (with backup to repository on);
- Azure Database for PostgreSQL flexible server.

Can each be sized for Vault, and how? For each workload:
- what lands in the repository;
- the policy;
- copies and archive;
- whether the calculator sizes it, or whether `cloud-db`'s decided models (#101) could express it faithfully;
- which builds this applies to.

## Answer

### Cosmos DB for PostgreSQL and Cosmos DB for MongoDB

**They can be sized: the backup to a repository is an all-full chain.**

**Target (cited).**
- A Cosmos DB backup policy with **backup to repository** turned on can write to a storage vault. Each schedule (Daily, Weekly, Monthly, Yearly) picks its own repository, and vaults are in the list.
- Without that option, Cosmos DB protection is Azure's continuous backup / PITR only, and nothing lands in a repository. That is the map's existing Out of scope line.
- Manual ("Take Backup Now") backups need a repository "with immutability disabled", so they can't land in a vault.
- As for SQL (#98), VB for Azure integrates with Azure-edition Vault only.

**Which accounts (cited).**
- Backup to repository is "supported for Cosmos DB for PostgreSQL accounts and Cosmos DB for MongoDB accounts of MongoDB versions 5.0 and later".
- The general protection list names "MongoDB RU-based" and needs server version 4.4 or later. So a 4.4 RU account is protected but has no repository backup.
- The supported-API list omits MongoDB vCore. The docs don't explicitly reject it.
- NoSQL, Gremlin and Table accounts get continuous backup only. Repository backup is documented for PostgreSQL and MongoDB only.

**What lands (cited).**
- A worker "create[s] a backup file of user data contained in the database" and stores it "in the native Veeam format".
- For Cosmos DB for PostgreSQL, the database account needs permissions "to perform database dumping operations", which makes it a dump.
- For MongoDB, the docs don't say what kind of file it is.
- Neither has CBT documented.

**Chain (cited).** "The forever forward incremental backup method is not implemented for Cosmos DB for PostgreSQL and Cosmos DB for MongoDB accounts — during every backup session, Veeam Backup for Microsoft Azure creates a full backup in the regular backup chain." The archive chain is all fulls too.
- **Caution:** the Cosmos archiving page's worked example still describes incrementals and "rebuild the full backup". That example appears word for word on the PostgreSQL archiving page. It is shared boilerplate, and the chain pages override it.

**Size per full (cited).**
- The Cosmos cost estimator assumes each backup is the source size (1:1).
- Cosmos DB for PostgreSQL is the exception: its backup "may occur to be significantly larger than the size of the source data".
- So for Cosmos for PostgreSQL, a source-size input with no reduction can **undersize** the figure. The docs give no ratio.

**Policy (cited).**
- There are four schedules: Daily (several restore points a day at chosen hours), Weekly, Monthly and Yearly.
- Retention is set in days or months.
- Harmonized scheduling flags existing points (D/W/M/Y), which makes it GFS-like.
- Immutability on a vault is on and follows retention.
- Block generation applies. The note says appliances "initiate a dedicated generation for each type of the backup schedule configured in the … Cosmos DB backup policy settings". A generation is up to 10 days.
- In an all-full chain, each extra Daily run in a day is a whole extra full. The one-backup-a-day assumption of `cloud-db` (#101) costs more here than it does for SQL.

**Copies and archive (cited).**
- VBR's backup copy sources name Azure **VMs** only for VB for Azure, so there are no documented copies.
- The appliance's own archiving needs an Archive access tier repository. Vault is Cool tier, and Vault Archive isn't offered to VB for Azure. So Cosmos backups can't reach Vault Archive.

**Calculator (measured).**
- The public calculator has no Cosmos DB input. `/PublicCloud` `Db*` is a generic "database/PaaS" family with no engine selector.
- An all-full Cosmos chain is expressed exactly by either of #101's models with the change set to 100%:
  - `/PublicCloud` `Db*` with `Type` 0, `DbChangeRatePercent` 100 and `CompressionPercent` 0;
  - `/VmAgent` Vault with `ChangeRate` 100, `Reduction` 0 and `blockGenerationDays` 10.
- The two agreed on all four cases sent (450, 560, 460, 480 TiB for 10 TiB). Each figure is one full per kept point, plus 10 fulls for block generation.
- The equality is shown at 100% change only. At 1% change, #100 found that monthly GFS diverges between the two engines.

### Azure Database for PostgreSQL flexible server

**It can target Vault, but the chain is undocumented.**

**Target (cited).**
- A PostgreSQL backup policy's schedules can select a storage vault. The Daily and Weekly pages carry the same "Adding Storage Vaults" step.
- Backups are immutable on immutable repositories, and the immutability page lists "Azure Database for PostgreSQL" data.
- Manual backups need an immutability-disabled repository, as for Cosmos.

**What lands (cited).**
- The worker "Reads data from the processed PostgreSQL databases" and stores it "in the native Veeam format".
- Restore is per database. The docs don't say whether this is a dump, and they document no CBT.

**Chain: silent.**
- There is no PostgreSQL backup-chain or retention page: `azure_backup_chain_postgresql.html` returns 404.
- The PostgreSQL pages' "Backup Chain" link points to the "PostgreSQL Backup" how-it-works page, which describes no chain.
- The archiving example's incremental wording is the shared boilerplate noted above, so it isn't evidence.

**Block generation: silent.** The notes on the block generation and immutability pages name VM, SQL, Cosmos DB (and virtual network) and leave PostgreSQL out. Immutability itself is documented.

**Policy (cited).** The schedules (Daily several a day, Weekly, Monthly, Yearly), the days-or-months retention and harmonized scheduling are the same as for Cosmos.

**Copies and archive (cited).** There are no documented copies (VMs only). Archiving is to the Archive access tier only, as for Cosmos.

**Calculator.**
- There is no PostgreSQL input.
- Which of #101's models fits can't be chosen from the docs. They give two bounds:
  - `/VmAgent` at 100% change (if every session is a full);
  - `/PublicCloud` `Db*` with a user change rate (if incremental, with no documented change rate).

### Version (cited)

- All pages quoted are at build 13.2.0.193 (VBR 13.2, Azure plug-in 10).
- **PostgreSQL flexible server is new in 13.2.** The 13.2 What's New lists "Azure PostgreSQL Flexible Server backup and recovery".
- **Cosmos DB repository backup is older.** The VB for Azure 7 release notes (VBR 12.2) describe Cosmos DB for PostgreSQL backups to "hot, cool, and archive repositories, with optional immutability". That version doesn't mention MongoDB repository backup or vaults.
- Vault as a Cosmos target is confirmed at 13.2 only. The pre-13.2 dump holds no plug-in pages, so the docs are silent on earlier builds.

## Evidence

### Vault and repository targets

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_vdc_vaults.html: "Veeam Data Cloud Vault storage is a folder in an immutable blob container in the Cool access tier where Veeam Backup for Microsoft Azure stores … backups of Cosmos DB for PostgreSQL and Cosmos DB for MongoDB accounts, backups of databases hosted on Azure Database for PostgreSQL flexible servers, …"
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_cosmos_db_schedule_daily.html: "In the Repository section, select a repository where the created backups will be stored." The list includes vaults added as in "Adding Storage Vaults". `azure_cosmos_db_schedule_monthly` has the same step.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_postgresql_schedule_daily.html and `azure_postgresql_schedule_weekly.html`: "click Select repository and select a repository where the created backups will be stored", listing repositories added as in "Adding Backup Repositories or Adding Storage Vaults".
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_creating_cosmos_db_backups_manually.html and `azure_creating_postgresql_backups_manually.html`: the manual-backup repository "must have the Hot or Cool access tier assigned and must have immutability disabled".
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_vdc_console_settings.html: VBR "does not support adding storage vaults with immutability disabled".
- https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html: "Veeam Backup for Microsoft Azure supports integration with Azure Veeam Data Cloud Vault editions only." "Azure editions of Veeam Data Cloud Vault are backed by the Cool tier of Azure Blob storage."
- **Doc inconsistency.** https://helpcenter.veeam.com/docs/vbr/userguide/azure_repositories.html lists Cosmos DB but not PostgreSQL flexible server among repository contents. The `azure_backup_repositories` and `azure_vdc_vaults` pages list both.

### Cosmos DB accounts, contents and chain

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_cosmos_db_target_settings.html: "Storing backups in a repository is supported for Cosmos DB for PostgreSQL accounts and Cosmos DB for MongoDB accounts of MongoDB versions 5.0 and later." It also says accounts with "periodic backup or multi-region writes enabled" are not processed.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_limitations.html:
  - "Veeam Backup for Microsoft Azure allows you to protect only Cosmos DB accounts created using the following APIs: NoSQL, MongoDB RU-based, Apache Gremlin, Table and PostgreSQL."
  - "… supports backup of Cosmos DB for MongoDB RU-based accounts with server version 4.4 or later only."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_how_cosmos_db_backup_works.html:
  - Without the repository option, the appliance "uses continuous backup — a native Microsoft Azure capability".
  - With it, the worker is used "to create a backup file of user data contained in the database, transfers the data to the target backup repository and stores it in the native Veeam format."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_cosmos_db_processing_options.html:
  - For Cosmos DB for PostgreSQL, "The selected account must have permissions required to perform database dumping operations".
  - MongoDB is read with "the read-only primary/secondary keys".
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_backup_chain_cosmos_db.html: "The forever forward incremental backup method is not implemented for Cosmos DB for PostgreSQL and Cosmos DB for MongoDB accounts — during every backup session, Veeam Backup for Microsoft Azure creates a full backup in the regular backup chain."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_archive_chain_cosmos_db.html: during every archive session the appliance "creates a full backup … (that is, every incremental backup contains the full database data set)."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_cosmos_db_backup_retention.html:
  - "If you enable backup to a repository for a backup policy, Veeam Backup for Microsoft Azure retains restore points for the number of days defined in backup scheduling settings".
  - Outdated points are removed.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_cosmos_db_backup_cost.html:
  - The estimate assumes "the size of each backup is the same as the size of the source data (that is, the compression ratio is 1:1)".
  - "this does not apply to Cosmos DB for PostgreSQL backups since the size of each Cosmos DB for PostgreSQL backup depends on the type of backed-up data — as a result, the size of this backup may occur to be significantly larger than the size of the source data."

### PostgreSQL flexible server contents and chain

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_how_postgresql_backup_works.html: "Reads data from the processed PostgreSQL databases." "Transfers the data to the target backup repository and stores it in the native Veeam format." It has no chain, full or incremental wording.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_backup_chain_postgresql.html: 404. No other PostgreSQL chain or retention topic is in the navigation.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_postgresql_harmonized_scheduling.html: its "see sections Backup Chain and PostgreSQL Backup" links both point to `azure_how_postgresql_backup_works.html`.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_postgresql_backup_archiving.html:
  - The example says points are added "as incremental backups" and that the appliance will "rebuild the full backup".
  - The same example appears on `azure_cosmos_db_backup_archiving.html`, where the chain is documented as all fulls. It is shared template text.

### Policy, immutability and block generation

- https://helpcenter.veeam.com/docs/vbr/userguide/azure_cosmos_db_backup_policy_schedule.html and `azure_postgresql_backup_policy_schedule.html`: "Daily — the backup policy will create restore points repeatedly throughout a day on specific days." Weekly runs "once a day on specific days", Monthly "once a month", Yearly "once a year".
- `azure_cosmos_db_schedule_daily.html` and `azure_postgresql_schedule_daily.html`: "specify the number of days (or months) for which you want to keep restore points in a backup chain."
- `azure_cosmos_db_harmonized_scheduling.html` and `azure_postgresql_harmonized_scheduling.html`: the appliance "re-uses restore points created according to a more-frequent schedule … to achieve the desired retention for less-frequent schedules".
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_immutability.html:
  - The plug-in protects "VM, SQL, Cosmos DB for PostgreSQL, Cosmos DB for MongoDB, Azure Database for PostgreSQL and virtual network configuration data stored in backup repositories" by making it immutable.
  - "The immutability period is set based on the retention policy configured in the backup policy settings."
  - Its block generation note names "VM, SQL, Cosmos DB and virtual network configuration backup operations".
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_block_generation.html:
  - "A generation is a period of up to 10 days that extends the retention period configured for backups in the immutable backup chain."
  - "Backup appliances initiate a dedicated generation for each type of the backup schedule configured in the VM backup policy settings, SQL backup policy settings or in the Cosmos DB backup policy settings." PostgreSQL isn't named.
  - *Inference:* the page describes a generation in terms of incrementals extending older blocks. How it applies to an all-full chain isn't described. The calculator models it as 10 more days of points.

### Copies and archive

- https://helpcenter.veeam.com/docs/vbr/userguide/about_backup_copy.html (build 13.2.0.193): for VB for Azure, the source list has only "Backups of Microsoft Azure virtual machines created by Veeam Backup for Microsoft Azure."
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_backup_copy_console.html: "Backup copy can be performed only using Azure VM backup files stored in standard repositories …"
- `azure_cosmos_db_backup_archiving.html` and `azure_postgresql_backup_archiving.html`: "Enable the archiving mechanism by selecting a repository of the Archive access tier that will store archived data." The recommended minimum is 180 days. A vault is Cool tier (above).

### Version

- https://helpcenter.veeam.com/wn/vdp/13.2/cloud_workload_protection.html: "Azure PostgreSQL Flexible Server backup and recovery — Enhance your database protection by adding real backups with optional immutability."
- https://helpcenter.veeam.com/rn/veeam_backup_azure_7_0_release_notes.html ("Azure Cosmos DB protection"): it describes adding "an extra backup layer on top of native Azure capabilities … utilizing hot, cool, and archive repositories, with optional immutability through Azure Storage." It names PostgreSQL, not MongoDB.
- KB4360 (https://www.veeam.com/kb4360): plug-in 10 (13.10.0.122) ships with VBR 13.2, released 2026-12-01.
- `comnam90/veeam-docs-vbr-dump` has no `azure_*` pages, so there is no pre-13.2 copy of any page above.

### Calculator (measured)

**Public OpenAPI** (`/vse/api/swagger/v1/swagger.json`):
- The paths are `/BackupServer`, `/Cdp`, `/Db`, `/EntraId`, `/FileToTape`, `/Kasten`, `/Mongo`, `/One`, `/PublicCloud`, `/Securiti`, `/ServerVersion`, `/Tape`, `/Unstructured`, `/VB365`, `/Vbsf`, `/VmAgent` and `/VmReplication`.
- No schema property or enum mentions Cosmos or PostgreSQL.
- `PublicCloudInputs` describes `Db*` only as "the database/PaaS workload", with no engine field.
- `/Db` covers "Oracle, SQL Server, SAP HANA, or Db2 instances backed up via the Veeam database plugins".
- `/Mongo` is documented as "Functionally identical to `/VmAgent`" and "The route name is historical and unrelated to MongoDB". It is not a Cosmos sizer.

**Measurements.** All are 10 TiB source with 30 daily days, on Azure. `/PublicCloud` requests are this one with the listed `DbObjectRetention.Gfs`:

```json
{"Type":0,"DbSourceTb":10.0,"DbChangeRatePercent":100,"CompressionPercent":0,
 "DbObjectRetention":{"Days":30,"Gfs":{"Weeks":0,"Months":0,"Years":0}},
 "DbSnapRetention":{"Days":0,"Gfs":{"Weeks":0,"Months":0,"Years":0}},
 "Immutability":true,"DbImmutabilityDays":0,"GrowthRatePercent":0,"GrowthRateScopeYears":0}
```

`/VmAgent` requests are `vcalc.py vm --tb 10 --days 30 --change 100 --reduction 0 --platform azure` plus the GFS flag: Vault flags, `blockGenerationDays` 10, immutability 30.

| GFS | `/PublicCloud` `dbCapacityTb` | `/VmAgent` `vault_tb` | Fulls |
|---|---|---|---|
| none | 450 | 450 | 35 daily (whole weeks) + 10 block generation |
| Months 12 | 560 | 560 | + 11 monthlies |
| Years 1 | 460 | 460 | + 1 yearly |
| Weeks 8 | 480 | 480 | + 3 weeklies beyond the 5 daily weeks |
| Weeks 4, Months 12, Years 1 (`/VmAgent` only) | — | 560 | same as Months 12 |

- `/VmAgent` reported `immut_overhead_tb=100.0` in every case.
- Adding the unknown keys `"DbType":"CosmosDbMongo","DbEngine":2` to the base `/PublicCloud` request left the figure at 450. They are not honoured (as #100 found, `/PublicCloud` drops unknown keys).

## Still open

- **PostgreSQL flexible server chain and CBT.** Is every session a full or an incremental? The docs are silent, so neither `cloud-db` model can be picked for it.
- **PostgreSQL block generation on vaults.** It is undocumented. Immutability itself is documented.
- **Cosmos DB for PostgreSQL backup-to-source ratio.** It is documented as possibly "significantly larger" than the source, with no figure. A source-size input may undersize it.
- **Cosmos DB for MongoDB backup format** (dump or otherwise) and its ratio to the source. The estimator assumes 1:1.
- **MongoDB version floor.** Repository backup needs 5.0 or later; general protection needs 4.4 or later. Both pages are current.
- **MongoDB vCore.** It is omitted from the supported-API list, not explicitly rejected.
- **Builds before 13.2.** Vault as a target for these workloads is confirmed at 13.2 only. Cosmos for PostgreSQL repository backup dates from plug-in 7 (VBR 12.2). When MongoDB repository backup and vault targets arrived is undocumented in either corpus.
- **Block generation on an all-full chain.** The docs describe the generation in terms of incrementals. The calculator's +10 days of fulls is its model, not a documented figure.
