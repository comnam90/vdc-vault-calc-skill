# How VB for Azure and VB for AWS set immutability on Vault, and what `/PublicCloud`'s immutability input changes

Answers issue #78, the cloud immutability branch of map #74. The doc findings come from
the official Veeam Help Center: the VBR 13 user guide (build 13.2.0.193 in the
`veeam-kb` index) and the Veeam Data Cloud user guide. Each key sentence was
re-checked with `curl -sL '<url>?ver=13'` on 2026-12-08. The API findings were
observed against the live public API (`POST https://calculator.veeam.com/vse/api/PublicCloud`)
on 2026-12-08, using synthetic inputs.

## Short answer

- **On the appliances, immutability comes only from retention.** VB for Azure and
  VB for AWS (Veeam Plug-in for Microsoft Azure / for AWS) lock each backup for the
  backup policy's retention plus block generation. The add-vault wizard has no
  immutability period field. Its only immutability control is a forced-on
  "immutable for the entire duration of their retention policy" check box.
- **Block generation is added on top:** up to 10 days on Azure and up to 25 days on
  AWS.
- **The docs give no retention minimum for an appliance policy that targets a
  Vault, and they never apply Vault's 30-day immutability minimum to appliances.**
  That minimum is documented for VBR's own Vault repositories. Because the lock is
  retention plus generation, a retention of at least 30 days (the CLI's
  `days >= 30` rule, kept by map #74) already guarantees a lock of at least 30 days.
- **On `/PublicCloud`, an immutability value at or below the retention days has no
  effect,** on either provider and at 30 or 60 days. Values below 30 (tested 1, 15
  and 29) also have no effect.
- **Only a value above the retention days changes `vault_tb`.** Each extra day adds
  exactly one daily increment. No appliance setting can produce that
  configuration.

## Docs findings

### 1. The immutability period is set from retention

Both appliance overview pages say it in the same words:

> "The immutability period is set based on the retention policy configured in the backup policy settings."

- VB for Azure: https://helpcenter.veeam.com/docs/vbr/userguide/azure_immutability.html
- VB for AWS: https://helpcenter.veeam.com/docs/vbr/userguide/aws_immutability.html

The retention itself is set per schedule (daily, weekly, monthly, yearly). For
image-level backups it is a number of days or months:
https://helpcenter.veeam.com/docs/vbr/userguide/azure_vm_schedule_daily.html ("specify
the number of days (or months) for which you want to keep restore points").

### 2. Block generation is added (Azure 10, AWS 25)

- **Azure.** "A generation is a period of up to 10 days that extends the retention
  period configured for backups in the immutable backup chain." The full gets
  retention + 10 days, and each later backup in the generation gets
  retention + (10 − N).
  https://helpcenter.veeam.com/docs/vbr/userguide/azure_block_generation.html
- **AWS.** "A generation is a period of up to 25 days". The page's own example is a
  30-day retention that gives a 55-day lock on the full.
  https://helpcenter.veeam.com/docs/vbr/userguide/aws_block_generation.html
- **One generation per schedule.** Both pages say "Backup appliances initiate a
  dedicated generation for each type of the backup schedule". So daily, weekly,
  monthly and yearly restore points each get their own retention-plus-generation
  lock.
- **Changing retention changes the lock.** Both pages warn that changing the
  policy's retention changes the lock of new backups only ("this will not affect
  the expiration date of the restore points that have been already created"). That
  confirms retention is the input that drives the lock.

### 3. There is no separate immutability setting

- **On a storage vault:** the "Choose Target Folder" step of the Add External
  Repository wizard, which is how a Vault is added for an appliance, has the same
  note for both providers:

  > "Veeam Backup & Replication does not support adding storage vaults with immutability disabled. That is why you will not be able to clear the Make backups immutable for the entire duration of their retention policy check box."

  - Azure: https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_vdc_console_settings.html
  - AWS: https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_vault_settings.html

  The wizard's other steps cover the appliance and name, choosing the vault,
  encryption and the mount server. None of them has an immutability period:
  https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_vdc_add_console.html,
  https://helpcenter.veeam.com/docs/vbr/userguide/aws_repositories_add_vault_console.html
- **On a customer-owned repository:** immutability is a yes/no check box that the
  appliance sets from the bucket or container's own lock settings, with no period.
  - Azure: https://helpcenter.veeam.com/docs/vbr/userguide/azure_repository_ui_settings.html
  - AWS: https://helpcenter.veeam.com/docs/vbr/userguide/aws_repository_add_folder.html
  - On AWS, the bucket must have no default Object Lock retention period
    (aws_immutability.html, linked above).
- **In the backup policy:** immutability has no field of its own. On AWS, a policy
  targeting an immutable repository "must configure at least one schedule":
  https://helpcenter.veeam.com/docs/vbr/userguide/aws_add_policy_schedule_retention.html

### 4. Vault's 30-day minimum is documented for VBR only

- **13.2 wording.** The VBR page
  https://helpcenter.veeam.com/docs/vbr/userguide/data_cloud_limitations.html says
  "The default and minimum immutability period is 30 days for Veeam Data Cloud
  Vault and 180 days for Veeam Data Cloud Vault Archive". It adds that the enforced
  minimum "does not apply to existing Veeam Data Cloud Vault created before Veeam
  Backup & Replication build 13.1.0.41".
  - The page sits under Backup Infrastructure Components > Object Storage
    Repositories. It describes VBR's own Vault repositories, where VBR sets the
    period when you configure the vault.
  - No appliance page repeats the minimum or links to it.
- **Pre-13.2 wording.** The pre-13.2 dump (`comnam90/veeam-docs-vbr-dump`, latest
  copy of `docs/data_cloud_limitations.md` committed 2026-03-07) says only that
  immutability "is enabled for 30 days" by default and "You can modify the
  immutability period". It never says "minimum".
  - The dump carries no VB for Azure or VB for AWS pages at all: no
    `azure_*`/`aws_*` immutability, block generation or vault page. So the
    appliance findings above have no pre-13.2 cross-check.
- **VDC Vault guide.** It says "The default retention period is 30 days to ensure
  compliance with regulatory requirements. Organizations can configure extended
  retention based on their policies in the Veeam Backup & Replication console."
  (https://helpcenter.veeam.com/docs/vdc/userguide/vault_security_details.html,
  confirmed with curl).
  - It doesn't say whether this binds an appliance policy, so this note doesn't rely
    on it.

### 5. No retention minimum is documented for an appliance policy targeting Vault

**Not found.** These searches turned up no retention floor for an appliance policy
that targets a storage vault or an immutable repository:

- `veeam-kb` searches (VBR 13 latest) for:
  - "backup policy retention days minimum immutable repository storage vault"
  - "storage vault minimum retention period backup policy 30 days Veeam Data Cloud Vault backup appliance"
  - "Veeam Plug-in for Microsoft Azure / for AWS Veeam Data Cloud Vault repository"
- The VDC Vault guide (`vdc-vault`) search for "storage vault immutability period
  workload".
- These pages, read in full:
  - the Azure and AWS immutability, block generation and add-vault pages
  - the Azure daily schedule page
  - the AWS schedule page

The Azure block generation example even uses a 5-day retention on an immutable
repository. That example uses a generic immutable repository, not a vault.

## API findings: `/PublicCloud`

### What the CLI sends

`build_cloud` in `vcalc.py` always sends `"Immutability": true` and
`"VmImmutabilityDays": <--immut>`, where `--immut` defaults to `--days`. The CLI
rejects `--immut` below 30 (exit 2), so values under 30 were sent with
`tools/probe.py --set`, which skips the CLI rules.

### Measurements

These are 10 TiB, change 1%, reduction 50%, no GFS. One daily increment is
0.05 TiB. The table shows `vault_tb` (`data.vmResults.objectRes.capacityTB`):

```bash
python3 tools/probe.py --set VmImmutabilityDays=<N> --pick vmResults.objectRes.capacityTB \
  -- cloud --platform <azure|aws> --tb 10 --days <30|60>
# immutability off: --set Immutability=false instead
```

| Platform | Days | Off | 1 | 15 | 29 | = days | days+1 | days+15 | days+30 |
|---|---|---|---|---|---|---|---|---|---|
| azure | 30 | 6.70 | 7.20 | 7.20 | 7.20 | 7.20 | 7.25 | 7.95 | 8.70 |
| azure | 60 | 8.10 | 8.60 | 8.60 | 8.60 | 8.60 | 8.65 | 9.35 | 10.10 |
| aws | 30 | 6.70 | 7.95 | 7.95 | 7.95 | 7.95 | 8.00 | 8.70 | 9.45 |
| aws | 60 | 8.10 | 9.35 | 9.35 | 9.35 | 9.35 | 9.40 | 10.10 | 10.85 |

GFS case: 10 TiB, change 1%, days 30, weeks 4, months 12, years 1:

| Platform | Off | 0 (falls back to days) | 30 | 90 |
|---|---|---|---|---|
| azure | 9.45 | 9.95 | 9.95 | 12.95 |
| aws | 9.45 | 10.70 | 10.70 | 13.70 |

### What the figures show

- **Below or equal to days: no effect.** It makes no difference whether the value is
  1, 15, 29 or equal to days, on either provider at 30 or 60 days. Sub-30 values are
  accepted silently and change nothing. A value of 0 falls back to days (same
  figure).
- **Above days: one increment per extra day.** Each day above retention adds exactly
  0.05 (one daily increment): +0.05 at days+1, +0.75 at days+15 and +1.50 at
  days+30. It's the same on both providers, and on the GFS case too, where +60 days
  gives +3.00.
- **The lock beyond retention is close to a longer retention, but not the same.**
  Azure days 30 / immut 60 is 8.70, while days 60 / immut 60 is 8.60. AWS gives 9.45
  and 9.35 for the same pair. The difference is 0.10 on both.
- **Block generation is the only immutability overhead at or below days.** On versus
  off adds 0.50 on Azure (10 increments) and 1.25 on AWS (25 increments), at both 30
  and 60 days. That matches the documented 10- and 25-day generations.
- **One generation in total, even with GFS.** The GFS case adds the same 0.50 and
  1.25. So the API seems to apply one generation for the whole chain. The docs start
  a dedicated generation per schedule type (§2), so GFS restore points may each carry
  their own generation's worth of locked data that the calculator doesn't model.
  This is an observation, not a correction. Per map #74, calculator figures are not
  adjusted.

## What this means for map #74 (not decided here)

- **`cloud`'s default already matches the documented behaviour.** `--immut` defaults
  to `--days`, so `VmImmutabilityDays` equals the retention days and the figure is
  retention + block generation.
- **Only an explicit `--immut` above `--days` changes `vault_tb`.** That models a lock
  longer than retention, which neither appliance can be configured to set (§3).
- **`--immut` at or below `--days` never changes the figure.** That holds even below
  30, so the `immut >= 30` check rejects inputs that would have had no effect anyway.
- **`days >= 30` remains the rule that carries Vault's minimum,** as map #74 already
  settled. A lock of retention + 10 or + 25 days is then always at least 30 days.
- **Open question for the spec:** whether to drop, fix to `--days`, or keep
  `cloud --immut`. Copies are unaffected, because a `cloud` copy is a VBR job sized on
  `/VmAgent`, where VBR's own Vault immutability setting exists.
