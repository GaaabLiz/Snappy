# Configure snapshot and backup behavior

## Settings → Snapshots

- **Catalogue path** selects the directory containing snapshot data. The default is Snappy's application data directory plus `catalogue`.
- The catalogue chooser offers **Local folder** and **Network share**. For a share, mount it first, select its mounted directory, then choose **Use catalogue** and confirm **Configure**. Snappy checks create, modify, rename, and delete access and validates the catalogue locks. It saves the share identity with the path. On another computer, mount the same share at an accessible path and configure it as a network share; do not point at a different share with copied metadata. Resolve a missing mount, permission failure, active lock, or identity mismatch before retrying.
- **Snapshot tags** defines reusable tags. The default list is empty; tag names must be non-empty and unique.
- **Custom data** defines extra metadata fields. The default list is empty. Choose **Free text** for an unrestricted string or **Predefined values** for a required list of unique choices. Each key is required and unique. Add or select a row, edit its type or allowed values, then choose **Apply**; use **Remove** to remove a definition.
- **Grant Everyone full control** grants that Windows permission to installed folders and their contents. Default: on Windows it is enabled; on other systems it is off.
- **Clear attached folders before installation** clears local attached folders before copying a snapshot. Default: on. This can remove local files that are not in the snapshot; review the destination and preserve needed work first.
- **Copy strategy** is Standard by default; Verified is available and retries when the source changes during copying.
- **Metadata to preserve** is Basic by default. Extended preserves additional filesystem metadata where supported.

Example: use tags such as `work` and `personal` to group snapshots, then add a custom **Predefined values** field such as `environment` with `test`, `staging`, and `production`. Keep **Clear attached folders before installation** on only when replacing every local file in those folders is intended. Use **Verified** copying when local files may change during capture; choose **Extended** metadata when the target system supports the attributes your workflow needs.

## Settings → Backups

- **Backup path** is the directory for backup archives. The default is Snappy's application data directory plus `backups`.
- **Temporary archive directory** uses an automatic location by default; choose a different directory only when its space and permissions are suitable.
- **Move deleted backups to Trash** is off by default. When on, deleted archives go to the system Trash; when off, they are permanently deleted.
- **Enable pre-installation backup** is on by default and backs up existing local destination folders.
- **Enable pre-edit backup** is off by default and backs up the stored snapshot before editing.
- **Enable pre-update backup** is on by default and backs up the stored snapshot and existing local folders before **Update with local**.
- **Enable pre-deletion backup** is on by default and backs up the stored snapshot before deletion.
- **Maximum expanded archive size** defaults to 100 GiB; choices are 25, 50, 100, 250, and 500 GiB.
- **Maximum archive entries** defaults to 1,000,000; choices are 100,000, 500,000, 1,000,000, and 2,000,000.
- **Backup ZIP compression** defaults to level 6; level 1 is faster, level 9 aims for a smaller ZIP.
- **Clear backups** permanently deletes all application backup files after confirmation.

These are independent controls: the archive limits protect import and extraction operations, while the backup path controls where backup archives are written. Make sure both locations have enough free space.

Before a planned delete or installation, review the matching automatic-backup switch and the backup folder's free space. A higher expanded-size or entry limit allows larger archives but does not add disk space. Choose level 1 when creating backups quickly matters more than ZIP size; use level 9 for a smaller archive when the source files compress well.
