# Deriving `--tb` from an RVTools export

Question (#80, map #74): how should an agent turn an RVTools export into the `vm --tb` source size? What do the RVTools columns mean? What does VBR actually read from a VMware VM? Does the proposed rule hold?

Sources were read on 2026-12-08:
- **RVTools:** the RVTools 4.8.2 documentation PDF (dated September 2, 2026), linked from Dell's RVTools page.
- **vSphere:** the vSphere Web Services API reference.
- **Veeam:** the VBR v13 user guide on helpcenter.veeam.com (pages apply to build 13.2), cross-checked against the pre-13.2 v13 pages in `comnam90/veeam-docs-vbr-dump`, which say the same; and the Veeam Backup & Replication Best Practice Guide.

No live API figures are quoted, and this note changes no code. RVTools stays guidance only (#74, Out of scope).

## Answer

- **Units are binary.** RVTools' `MiB` columns are MiB (2^20 bytes), and vSphere reports the underlying values in bytes. Divide a MiB total by 1024² (1,048,576) to get TiB, and pass it as `--tb` without `--source-unit tb`. Older exports label the same columns `MB`.
- **VBR reads close to guest-used capacity, not provisioned capacity.**
  - It skips unallocated regions of thin disks, and it doesn't store pre-allocated but unused space.
  - On NTFS guests it also drops deleted-file blocks and pagefile/hiberfil blocks by default.
  - Veeam's Best Practice Guide sizes on "the amount of disk space in use" by the machines.
  - So vPartition (guest-used) is the right primary input, and vDisk `Capacity MiB` (provisioned) is a conservative fallback.
- **It isn't the job's "source size".** The job session `Processed` counter is "total size of all VM disks processed by the job", which is provisioned capacity. The figure to compare an RVTools estimate with, for a customer already running VBR, is `Data size` in a full restore point's Backup Properties ("amount of data before data reduction").
- **The proposed rule mostly holds.** Its known biases:
  - **It under-counts** on non-NTFS guests (BitLooker is NTFS-only), on Linux swap partitions, and on disks with no guest volume on a VM that has other volumes.
  - **It over-counts** on VMs that fall back to provisioned capacity (powered off, no Tools, templates), and on guest volumes VBR skips (independent disks, physical-mode RDMs, in-guest iSCSI).
- **A per-disk refinement is available.** RVTools' vPartition `Disk Key` maps partitions to vDisk rows. That lets an agent catch unmapped disks and drop the disks VBR skips, instead of choosing per VM. See [A per-disk reading](#a-per-disk-reading).

**Recommendation for the guidance:**
- Sum vPartition `Consumed MiB` per VM, using `Capacity MiB − Free MiB` when Consumed is missing. Exclude templates, SRM placeholders and rows with an empty `Free MiB`.
- For VMs left with no usable vPartition rows, add vDisk `Capacity MiB`, leaving out independent and physical-mode RDM disks.
- Convert the total to TiB.
- Tell the user which VMs fell back to provisioned capacity, and that the figure is an estimate, low for non-Windows guests and high for fallback VMs.
- If VBR already backs these VMs up, prefer the full restore point's `Data size`.

## RVTools columns

From the RVTools 4.8.2 documentation (page numbers are the PDF's):

| Tab / column | Meaning (paraphrased, short quotes) | Page |
|---|---|---|
| vPartition (tab) | One row per guest disk/volume per VM, shown "if the VMware Tools are active". The tab holds the "guest" information, split out from vDisk because aggregating them was wrong when a virtual disk held more than one partition (release notes). | 31, release notes |
| vPartition `Capacity MiB` | "Total capacity of the disk (in MiBs)." | 32 |
| vPartition `Consumed MiB` | "Total consumed capacity of the disk (in MiBs)." Added as `Consumed MB` in 3.9. | 32, release notes |
| vPartition `Free MiB` | Free space "retrieved by VMware Tools"; "empty when the information from VMware tools is not available". | 32 |
| vPartition `Disk` | Name of the disk in the guest OS, e.g. `C:\`. | 31 |
| vPartition `Disk Key` | "can be used to map vDisk disk with disk partition". | 31 |
| vDisk `Capacity MiB` | "Total capacity of the disk (in MiBs). This is part of the virtual machine configuration": the provisioned size. | 27 |
| vDisk `Thin`, `Raw`, `Disk Mode`, `Raw Comp. Mode` | Thin-provisioning flag, RDM switch, persistence mode, and RDM compatibility mode (`physicalMode` / `virtualMode`). | 27–29 |
| vInfo `Total disk capacity MiB` | "The sum of all "Capacity MiB" columns in the tab page vDisk for this VM." | 10 |
| vInfo `Provisioned MiB` / `In use MiB` | Datastore-level storage committed to / in use by the VM across all datastores. | 12 |
| `Template`, `SRM Placeholder` | On vInfo, vDisk, vPartition and other VM tabs: "specifies if this is a template or not" / "if this is a SRM placeholder or not". | 8, 26, 31 |

- **Units.** The section "MB versus MiB" (p. 109) says that "since version 4.10" columns formerly labelled KB/MB are labelled KiB/MiB, because the vSphere values were always binary. The vSphere API's `GuestInfo.DiskInfo` gives `capacity` and `freeSpace` "in bytes", with `freeSpace` "retrieved by VMware Tools", and `mappings` ("VirtualDisks backing the guest partition, if known", since API 7.0). RVTools' vPartition text mirrors these field descriptions. Treat a `MB` header in an older export as MiB.
- **vInfo `In use MiB` is not guest-used.** It is datastore space: a thick disk counts in full, and snapshots and VM swap files count too. The Best Practice Guide also warns against reading used capacity off the storage array. Use vPartition for guest-used capacity.

## What VBR reads from a VMware VM

All quotes are from the VBR v13 user guide. The same text is in the pre-13.2 dump unless the item says otherwise.

- **Thin disks: unallocated space is skipped.** "For VMs with virtual disks in thin format, Veeam Backup & Replication also uses CBT during active full backup sessions to detect unallocated regions of virtual disks and skip them" ([Changed Block Tracking](https://helpcenter.veeam.com/docs/vbr/userguide/changed_block_tracking.html?ver=13)). On an NFS datastore, VBR "cannot leverage CBT on the first full run".
- **Unused space isn't stored.** Deduplication "does not store ... space that have been pre-allocated but not used", and "in the case of thin disks, the source-side Veeam Data Mover skips unallocated space" ([Data Compression and Deduplication](https://helpcenter.veeam.com/docs/vbr/userguide/compression_deduplication.html?ver=13)).
  - So a thick disk's unused space is read but not stored.
  - Provisioned capacity is an upper bound on what a full backup holds.
- **Deleted file blocks (BitLooker).** These are excluded by default, but "only on the VM guest OS with Microsoft NTFS" ([Deleted File Blocks](https://helpcenter.veeam.com/docs/vbr/userguide/dirty_blocks.html?ver=13)). On other file systems, deleted-but-unzeroed blocks are still in the allocated image, so the backup can exceed guest-used capacity.
- **Swap.**
  - By default VBR reads the NTFS MFT to find pagefile.sys and hiberfil.sys blocks, and "excludes these data blocks from processing" ([Storage Settings](https://helpcenter.veeam.com/docs/vbr/userguide/backup_job_advanced_storage_vm_web.html?ver=13)). This was confirmed on the web-UI job settings page.
  - Swap exclusion works only on Windows NTFS ([Swap Files](https://helpcenter.veeam.com/docs/vbr/userguide/swap_files.html?ver=13)).
- **Disks VBR skips.** "RDM virtual disks in physical mode, independent disks, and disks connected through in-guest iSCSI initiator are not supported for VM backup, and are skipped from processing automatically" ([System Requirements: VMware vSphere](https://helpcenter.veeam.com/docs/vbr/userguide/platform_support_vm.html?ver=13)). Virtual-mode RDMs are backed up.
- **Templates.** VBR can back up VM templates, optionally in full backups only. Doing so "requires additional space in the backup repository" ([VMs and VM Disks](https://helpcenter.veeam.com/docs/vbr/userguide/exclude_vms.html?ver=13)).
- **The job's reported sizes.**
  - In session statistics, `Processed` is the "total size of all VM disks processed by the job", which is provisioned ([Viewing Job Session Results](https://helpcenter.veeam.com/docs/vbr/userguide/session_results.html?ver=13)).
  - `Read` is "the amount of data read from the datastore before compression and deduplication".
  - Backup Properties show `Original size` ("size of the selected VM") and `Data size` ("amount of data before data reduction") ([Viewing Backup Properties](https://helpcenter.veeam.com/docs/vbr/userguide/view_backup_properties.html?ver=13)).
  - A full restore point's `Data size` is the closest observed analogue of the calculator's source size: the calculator applies `--reduction` to the source itself.
- **Veeam's sizing guidance.**
  - The Best Practice Guide's [Data gathering](https://bp.veeam.com/vbr/1_Assessment/A_Data_gathering/Data_gathering.html) page measures "the amount of disk space in use by those machines". It warns that storage-array used capacity is distorted by array-side compression and deduplication.
  - It names Veeam ONE reports and RVTools as data sources.

## Evaluating the proposed rule

The rule:
- per VM, guest-used capacity from vPartition (`Consumed MiB`, else `Capacity − Free`);
- vDisk provisioned capacity only for VMs with no vPartition rows;
- never both for one VM;
- templates and SRM placeholders excluded;
- MiB to TiB by dividing by 1024².

It holds as a first-order estimate: it matches what VBR reads on the common case (Windows/NTFS, Tools running, VMDKs with volumes). Where it is biased:

| Case | Bias | Why |
|---|---|---|
| Non-NTFS guests (Linux ext4/XFS, also ReFS) | Under | BitLooker is NTFS-only, so deleted blocks still allocated on the virtual disk are backed up, but guest-used excludes them. The size of the gap depends on workload churn and isn't documented. |
| Linux swap partitions | Under | Swap exclusion is NTFS-only. A swap partition has no mounted filesystem, so (inference) it has no vPartition row and isn't counted. |
| Windows pagefile/hiberfil | Slight over | Guest-used includes them, but VBR excludes their blocks by default. |
| A disk with no guest volume on a VM that has other volumes (raw disks for a database, unformatted or offline disks, Windows dynamic spanned/striped volumes) | Under | The rule sees vPartition rows for the VM and never looks at vDisk, so the disk is dropped. VBR still backs up its allocated blocks. |
| Powered-off VMs, or Tools not running | Over | RVTools shows vPartition only "if the VMware Tools are active", so these fall back to provisioned capacity. VBR skips unallocated thin space and doesn't store unused thick space. |
| Rows with an empty `Free MiB` | Wrong if used | RVTools leaves Free empty when Tools data isn't available. Treat such a row as unusable, not as "0 free". |
| Independent disks, physical-mode RDMs | Over | VBR skips them, but their guest volumes appear in vPartition (or in the vDisk fallback). |
| In-guest iSCSI volumes | Over | VBR skips them. Inference: they show in vPartition as guest volumes with no matching vDisk `Disk Key`. |
| Templates | Correct only if the job excludes templates | VBR can back templates up (full-only optional). Excluding them is the right default. A template has no running Tools, so it would only fall back to provisioned capacity anyway. |
| SRM placeholders | Correct | No Veeam doc covers this, so this is reasoning: a placeholder is a shadow of a VM protected at the other site, so counting it would size that VM twice. |
| Linux mount points | Possible double count (unverified) | Several mount points can sit on one disk or share storage (bind mounts, btrfs subvolumes). Check for identical Capacity/Free rows on the same VM before summing. |

## A per-disk reading

The vPartition `Disk Key` (p. 31) and vSphere's `mappings` (API 7.0 and later, "if known") make a finer rule possible.

1. Drop template and SRM placeholder rows on both tabs.
2. Drop vDisk rows VBR skips: `Disk Mode` `independent_persistent` / `independent_nonpersistent` (vSphere `VirtualDiskMode`), and `Raw` with `Raw Comp. Mode` `physicalMode`. Drop vPartition rows whose `Disk Key` points at a dropped vDisk.
3. For each remaining vDisk with vPartition rows mapped to it, sum their `Consumed MiB` (else `Capacity − Free`), ignoring rows with an empty `Free MiB`.
4. Count each remaining vDisk with no mapped vPartition row at its `Capacity MiB`, and flag it to the user as provisioned.
5. For VMs whose vPartition rows have no `Disk Key` (older vSphere or RVTools, or keys that aren't known), fall back to the per-VM rule above.
6. Sum, then divide by 1024².

This removes the "partitionless disk" under-count and the independent/pRDM over-count. The other biases in the table stay: NTFS-only BitLooker, Linux swap, and fallback VMs.

## Sources

- RVTools 4.8.2 documentation (PDF, Dell): https://downloads.dell.com/RVTools/Rvtools.pdf (from https://www.dell.com/en-us/shop/vmware/sl/rvtools)
- vSphere Web Services API, `GuestInfo.DiskInfo`: https://developer.broadcom.com/xapis/vsphere-web-services-api/8.0U3/vim.vm.GuestInfo.DiskInfo.html
- vSphere Web Services API, `VirtualDiskMode`: https://developer.broadcom.com/xapis/vsphere-web-services-api/8.0U3/vim.vm.device.VirtualDiskOption.DiskMode.html
- VBR v13 user guide (helpcenter.veeam.com; each page applies to build 13.2, and the same text is in `comnam90/veeam-docs-vbr-dump`):
  - changed_block_tracking, compression_deduplication, dirty_blocks, swap_files, backup_job_advanced_storage_vm_web, platform_support_vm, exclude_vms, session_results, view_backup_properties.
- Veeam Backup & Replication Best Practice Guide, Data gathering: https://bp.veeam.com/vbr/1_Assessment/A_Data_gathering/Data_gathering.html
