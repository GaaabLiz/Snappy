# Create, restore, and recover backups

Snappy's **Backups** page lists backup archives created from a snapshot directory or its associated local directories. The table supports filtering by snapshot or backup type and sorting by creation time, file name, snapshot ID, type, or size.

## Create a manual backup

1. Open **Backups** and choose **Create backup**.
2. Select a snapshot, then choose **Associated Directories** or **Snapshot Directory**.
3. Wait for the archive to finish and check that it appears in the table.

Automatic backup switches are in **Settings → Backups**. Pre-install backup protects existing local destinations; pre-edit backs up the stored snapshot before editing; pre-update can back up both the stored snapshot and existing local folders; pre-deletion backs up the stored snapshot before removing it. Confirm the backup path has enough space.

## Restore or recover

1. Right-click a backup and choose **Restore**.
2. Read the archive and destination list in the preview confirmation. The confirmation distinguishes destinations to create from destinations to replace.
3. Continue only when the snapshot or local folder destination is correct.

For a backup of associated directories, **Recover in another folder** lets you choose an alternate folder. This is useful for inspection or recovery without writing to the original location. The snapshot-directory backup restores into the catalogue; it is not a local-folder restore.

**Open in Finder** opens the containing directory in the operating system file manager. **Delete** removes the archive; the Trash setting controls whether deleted backups are moved to the system Trash or permanently deleted. **Clear backups** in Settings deletes all application backup files. See [restore troubleshooting](../troubleshooting/troubleshoot.md).
