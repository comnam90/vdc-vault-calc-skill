# VB for Azure / VB for AWS and Veeam Data Cloud Vault

Research for issue #3 (map #1). It covers which Vault and Vault Archive options Veeam Backup for Microsoft Azure and Veeam Backup for AWS support, and how a VBR backup copy job (BCJ) of their backups works.

## Sources and versions

- **Veeam Backup & Replication 13** (What's New v13.1; user guide pages report build 13.1.1.18). The VB for Azure and VB for AWS docs now live inside this guide, under *Workloads > Microsoft Azure* and *Workloads > Amazon Web Services*. There they are called "Veeam Plug-in for Microsoft Azure" and "Veeam Plug-in for AWS".
- **Veeam Data Cloud Vault user guide.** This guide is unversioned. The pages cited here are dated 2026-08-17 to 2026-08-24.
- **Not available in the doc corpus:** the standalone VB for Azure v8.1 guide, and VB for AWS v10 (the `vbaws` guide is ingested only at 9.1, which is archived). VBR 13 links to both, but every claim below comes from the VBR 13 or Vault pages.
- All sources are official helpcenter.veeam.com pages. No internal sources were used.

## Answers

### 1. Direct backup to Vault (Foundation / Advanced)

**VB for Azure: yes.** A Veeam Data Cloud storage vault is a repository type that an Azure VM, SQL or Cosmos DB backup policy can target. It is stored as "a folder in an immutable blob container in the Cool access tier".
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_vdc_vaults.html
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_vdc_ui_settings.html
- The daily schedule's Repository list includes storage vaults: https://helpcenter.veeam.com/docs/vbr/userguide/azure_vm_schedule_daily.html

**Editions:** VB for Azure supports "Azure Veeam Data Cloud Vault editions only", which are backed by the Cool tier. https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html

**VB for AWS: yes, as of the VBR 13.1 plug-in.** The plug-in has two repository types: a backup repository (a customer S3 bucket), and a "Storage vault — a folder created by Veeam Data Cloud in an Amazon S3 bucket managed by Veeam". The page gives the plug-in version as "13.11." (verbatim). https://helpcenter.veeam.com/docs/vbr/userguide/aws_repositories.html

AWS constraints:
- Image-level backups can go only to storage vaults with the S3 Standard-IA storage class.
- AWS China and GovCloud regions are not supported.
- You must first create a Vault tenant for AWS.
- Source: https://helpcenter.veeam.com/docs/vbr/userguide/aws_repositories_add_vault_console.html

Vault AWS editions are Foundation Core, Foundation Non-Core and Advanced Core. There is no Advanced Non-Core and no Archive for AWS. https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html

The VBR 13.1 What's New lists "Veeam Data Cloud Vault support" for both AWS and Azure appliances. https://helpcenter.veeam.com/docs/vbr/wn/cloud_workload_protection.html

> **Contradiction.** The Vault guide says Vault "only integrates with Veeam Backup & Replication, Veeam Backup for Microsoft Azure and Veeam Kasten", which leaves out VB for AWS (https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html). The newer VBR 13.1 plug-in and What's New pages above document AWS storage vaults. The Vault page looks stale.

### 2. Immutability and block generation

**Inside VBR**, a Vault object storage repository has these immutability rules:
- The default and minimum immutability is 30 days for Vault and 180 days for Vault Archive. The maximum is 999 days.
- Immutability can't be disabled.
- Vaults created before build 13.1.0.41 keep their earlier, shorter value.
- Source: https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html
- The Vault guide gives the same 30-day default retention: https://helpcenter.veeam.com/docs/vdc/userguide/vault_security_details.html#retention-period

**On the appliances**, the docs set immutability from the backup policy's retention, plus a block-generation extension:
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_immutability.html
- https://helpcenter.veeam.com/docs/vbr/userguide/aws_immutability.html

**I found no appliance-side minimum** for storage-vault targets. So the 30-day minimum is documented for VBR repositories, but is *not stated* for VB for Azure or VB for AWS policies that write straight to a vault. Treat it as unconfirmed for appliances.

**Block generation length differs by appliance:**
- **VB for Azure: up to 10 days.** The first backup in a generation gets retention + 10 days. https://helpcenter.veeam.com/docs/vbr/userguide/azure_block_generation.html
- **VB for AWS: up to 25 days.** Its worked example: 30-day retention + 25 = 55-day immutability on a full. https://helpcenter.veeam.com/docs/vbr/userguide/aws_block_generation.html

The repo's 10 (Azure) and 30 (AWS) `blockGenerationDays` are VBR's object-storage values, not the appliance values.

### 3. Retention and GFS options in appliance backup policies

The Azure VM and EC2 backup policies offer four schedule types: Daily, Weekly, Monthly and Yearly. Combining them gives "harmonized scheduling", which keeps restore points longer. There is no VBR-style GFS flag on a backup chain.
- https://helpcenter.veeam.com/docs/vbr/userguide/azure_vm_backup_policy_schedule.html
- https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_schedule_retention.html

Retention for each schedule:
- Image-level backup retention is set in **days (or months)**.
- Snapshot retention is set as a number of restore points.
- Sources: https://helpcenter.veeam.com/docs/vbr/userguide/azure_vm_schedule_daily.html and https://helpcenter.veeam.com/docs/vbr/userguide/aws_schedule_daily.html

On AWS, if the target repository is immutable, you must configure at least one schedule. https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_schedule_retention.html

Azure global retention settings override policy retention for snapshots. https://helpcenter.veeam.com/docs/vbr/userguide/azure_vm_schedule_daily.html

### 4. Neither product can target Vault Archive directly (confirmed)

The docs support this in four places:
- **Archive only has VBR uses.** The Vault Archive edition (Azure Archive tier) is listed with exactly two uses, both in VBR: as the primary target for NAS (unstructured) backup, and as the archive tier of a SOBR. https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html#archive
- **Archive is a separate edition.** VB for Azure supports the "Azure editions", which are backed by the Cool tier. The Archive edition is described separately. https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html
- **A VB for Azure storage vault is Cool tier.** https://helpcenter.veeam.com/docs/vbr/userguide/azure_vdc_vaults.html
- **VB for AWS vaults must be S3 Standard-IA**, and there is no AWS Archive edition. https://helpcenter.veeam.com/docs/vbr/userguide/aws_repositories_add_vault_console.html

**Don't confuse this with the appliances' own "backup archiving".** VB for Azure (and VB for AWS) have a backup archiving feature that copies monthly or yearly restore points to an *archive repository*. On Azure that is a customer-owned blob container in the Archive access tier, and Veeam recommends at least 180 days of retention. This is not Vault Archive. https://helpcenter.veeam.com/docs/vbr/userguide/azure_vm_backup_archiving.html

### 5. BCJ of appliance backups to a SOBR of Vault + Vault Archive

**Feasible from VBR 13.1.** VBR 13.1 can register an appliance's storage vault as an **external repository**. It needs no shared keys, and the repository can then be used for restores and backup copy jobs.
- https://helpcenter.veeam.com/docs/vbr/wn/cloud_workload_protection.html
- External repository types include "Veeam Data Cloud Vault for AWS" and "Veeam Data Cloud Vault for Azure": https://helpcenter.veeam.com/docs/vbr/userguide/external_repository.html
- Wizards: https://helpcenter.veeam.com/docs/vbr/userguide/external_data_cloud_vault_azure.html and https://helpcenter.veeam.com/docs/vbr/userguide/external_data_cloud_vault_aws.html

**Before 13.1:**
- **Azure:** there is a workaround only. Veeam Support enables shared keys on the vault, and you add it as an Azure-type repository. https://helpcenter.veeam.com/docs/vdc/userguide/vault_considerations.html
- **AWS:** I found no documented route.

> **Contradiction.** One page says Azure BCJ "can be performed only using Azure VM backup files stored in standard repositories for which you have specified credentials of Microsoft Azure storage accounts" (https://helpcenter.veeam.com/docs/vbr/userguide/azure_backup_copy_console.html). That conflicts with the 13.1 external-vault path above and looks stale.

**Source settings:**
- The source is a read-only external repository. You can copy *from* it but not *to* it, and it can't be a target for backup or backup copy jobs. https://helpcenter.veeam.com/docs/vbr/userguide/external_repository.html
- If the appliance recreates the source chain, you need a new BCJ. https://helpcenter.veeam.com/docs/vbr/userguide/about_backup_copy.html

**Copy mode:** both immediate and periodic copy support backups created by VB for AWS and VB for Azure. https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_modes.html

**Retention and GFS:**
- The BCJ has its own short-term retention, plus GFS (weekly, monthly, yearly) using the synthetic or active full method.
- PowerShell has dedicated cmdlets for retention on external-repository BCJs: https://helpcenter.veeam.com/docs/vbr/powershell/new-vbrsimpleretentionpolicy_azure.html and https://helpcenter.veeam.com/docs/vbr/powershell/new-vbrgfsretentionpolicy_azure.html
- GFS limitations: https://helpcenter.veeam.com/docs/vbr/userguide/backup_copy_considerations.html
- **GFS must be enabled to reach Archive**, because the archive tier moves only "GFS full backups". https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html

**Encryption:**
- Every job that targets Vault must be encrypted. Using Vault only as a capacity extent instead needs capacity-tier encryption. https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html
- A Vault Archive extent needs archive-tier encryption. https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html

**SOBR shape:**
- Vault Archive accepts data only from a performance or capacity tier backed by the **Azure edition** of Vault. No other object storage provider can feed it.
  - https://helpcenter.veeam.com/docs/vdc/userguide/vault_editions.html#archive
  - https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html
  - https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier.html
- So **EC2 backups in an AWS-edition vault must be copied cross-cloud** to a SOBR whose Vault extent is the Azure edition. An AWS-edition Vault can't feed Archive.
- A SOBR has one archive extent.
- If the SOBR has a capacity tier, only the Move policy is available. Copy is available only for direct archiving from the performance tier. https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html

**Archive tier rules:**
- **Archive window: minimum 90 days (move policy).** *Correction (2026-12-02):* the live pages, updated 2026-09-16, say "If you use Veeam Data Cloud Vault Archive as the archive tier extent and apply the move policy, the minimum archiving period is set to 90 days." This appears on the limitations page and both wizard pages. An earlier version of this file quoted a stale 2026-08-12 revision of the wizard pages that said 180. The CLI's 90-day minimum is correct.
  - https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html
  - https://helpcenter.veeam.com/docs/vbr/userguide/new_archive_tier.html
  - https://helpcenter.veeam.com/docs/vbr/userguide/add_archive_tier.html
- **Immutability:** at least 180 days and at most 999. It is always on. The mode is either "for the entire duration of their retention policy" (GFS retention, floored at the minimum) or "minimum immutability period only". https://helpcenter.veeam.com/docs/vbr/userguide/veeam_data_cloud_archive_folder_web.html and https://helpcenter.veeam.com/docs/vbr/userguide/immutability_archive_tier.html
- **What gets archived:** only backup files in inactive chains that are older than N days. Incremental files can't be stored in the archive tier.
  - https://helpcenter.veeam.com/docs/vbr/userguide/archiving_job.html
  - https://helpcenter.veeam.com/docs/vbr/userguide/limitations_archive_tier.html
- **Gap: appliance backup copies aren't explicitly listed as archivable.** The archive tier's "Supported Types of Backup Files" list doesn't mention them (https://helpcenter.veeam.com/docs/vbr/userguide/archive_tier.html). It doesn't exclude them either. *Inferred:* GFS fulls created by a BCJ are the normal input to the archive tier, so archiving copies of Azure or EC2 backups should work. Confirm in a lab or with Veeam.

**Required version:** VBR 13.1, together with the matching 13.1 plug-ins.

## Checking the user's stated premises

| Premise | Verdict |
| --- | --- |
| VB for Azure and VB for AWS cannot target Vault Archive directly | **Confirmed** (§4). |
| The only route to archive is a VBR BCJ to a SOBR of Vault Foundation/Advanced + Vault Archive | **Confirmed**, with two qualifications: the Vault extent must be the **Azure** edition, and the BCJ needs GFS (§5). |
| Minimum immutability: 30 days for Vault, 180 days for Archive | **Confirmed for VBR repositories** (build 13.1.0.41+). **Not stated** for appliance-direct vault targets, where immutability = retention + block generation (§2). |
| (Repo and issue) 90-day archive move minimum | **Confirmed.** Live docs (2026-09-16) give a 90-day minimum for the move policy (§5). |

## Impact on downstream tickets

- **#5 (`cloud` command):**
  - Both appliances can write directly to Vault. AWS needs the 13.1 plug-in and S3 Standard-IA.
  - Block generation is 10 days on Azure and 25 days on AWS. Check what `/PublicCloud` assumes before reusing VBR's 10/30.
  - Policy retention is set in days or months per schedule (daily, weekly, monthly, yearly). It is not GFS.
  - Don't enforce a 30-day minimum as a documented appliance rule.
- **#7 (cloud BCJ to Vault + Archive):**
  - Needs VBR 13.1 and an external-repository source.
  - GFS is required for archiving.
  - Encryption is required for both the Vault job and the archive tier.
  - The SOBR's Vault extent must be the Azure edition, so EC2 sources are cross-cloud.
  - The archive move must be at least 90 days (move policy), and archive immutability at least 180 days.
- **Repo:** `ARCHIVE_MIN_MOVE = 90` in `vcalc.py` matches the live docs. No change is needed.
