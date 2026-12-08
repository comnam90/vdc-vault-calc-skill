# Glossary

**Vault**: Veeam Data Cloud Vault (Foundation or Advanced), the object-storage target this plugin sizes. Purchased and metered in TiB. Minimum immutability is 30 days.

**Vault Archive**: The archive tier of Vault. Minimum immutability is 180 days. Data reaches it only by being offloaded from a scale-out backup repository whose performance or capacity tier is Vault.

**Workload**: What is being protected and where its backup is produced: VM/Agent (by VBR), NAS/Object (by VBR), or Public cloud VM (by Veeam Backup for Microsoft Azure or Veeam Backup for AWS).

**Primary backup**: The first backup of a workload into a target, produced by the job that reads the workload.

**Scale-out backup repository (SOBR)**: A VBR repository made of tiers: a performance tier, an optional capacity tier (object storage that backups are copied or moved to), and an optional archive tier (Vault Archive). Vault can be the performance tier or the capacity tier.

**Backup copy job (BCJ)**: A VBR job that copies an existing backup to a further target with its own retention and immutability. The only way to get public cloud VM backups into Vault Archive is a BCJ to a scale-out backup repository built from Vault with Vault Archive.

**Forever forward incremental**: A backup chain of one full plus daily increments, where each day the oldest increment merges into the full, so an N-day policy keeps N + 1 restore points. It's what VBR writes to Vault for a backup job or BCJ with no GFS. With GFS on, the chain is forward incremental instead: periodic fulls, with whole chains kept.

**Hardened repository**: A Veeam Hardened Repository: an on-premises Linux repository with XFS block cloning and immutability. The only repository that isn't Vault that this plugin sizes. It isn't bought as Vault, so its storage is never counted in a Vault total.

**Local target**: A target that is a hardened repository. It can be a primary backup's target or a scale-out backup repository's performance tier.

**Target**: One place backups land that is sized on its own: a Vault, a Vault with Vault Archive, or a local target. A sizing result reports one figure per target, plus the Vault total.

**Source data**: The properties of what is being protected: size, daily change, and growth. A backup copy job always has the same source data as the backup it copies.

**Target policy**: What each target sets for itself: retention (days and GFS), immutability, platform, archive settings, and compression. A backup copy job takes compression from its source unless it sets it explicitly. Its other target-policy settings are its own.

**Migrated history**: Years of existing backups brought into Vault at the start of the sizing period. It's set once for the whole sizing, and its GFS restore points count as already kept on every target.

**Sizing period**: The span of time a sizing result covers, such as the first year or a three-year term. It's separate from retention: GFS retention can be longer than the sizing period, and then only the restore points kept by the end of the period are sized. With no sizing period given, a sizing covers full retention.

**Vault rules**: The minimums VBR enforces for Vault and Vault Archive targets: immutability, archive move period, and the GFS points needed for archiving. The CLI checks them before it calls the calculator.
