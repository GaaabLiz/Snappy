# Create your first snapshot

A snapshot captures the current contents of one or more local folders and stores them in the active catalogue. Create one after selecting the folders whose state you want to preserve.

## Before you begin

- Confirm the catalogue is available and has enough free space.
- Check that each source folder is the intended folder and is readable.
- Decide whether the snapshot should include every file in those folders. Snappy captures the selected folders; it does not infer which files are disposable.

## Create the snapshot

1. Open **Catalogue** and select **Create snapshot**.
2. On **Details**, enter a non-empty name. Add a description, author, tags, or configured custom data if they help identify this state.
3. Open **Folders** and add each local folder to capture. You can choose a starred folder from the picker when you have configured favorites.
4. Review the folder list and remove any unintended entry using its context menu.
5. Select **CREATE SNAPSHOT** and wait for the operation to finish.

The snapshot appears in the catalogue after the operation completes. If creation fails, use the displayed error and application log to identify the inaccessible path or copy problem, then retry after correcting it.

## Verify the capture

Select the new row and use **Verify integrity** to check the stored snapshot. Use **Update / Compare** to compare it with its associated local folders. These actions answer different questions: integrity checks stored data, while comparison reports differences from the current local state.

Next: [review the catalogue](../catalogue/catalogue.md), [compare local changes](../comparison/compare-and-update.md), or [create a backup](../backups/backups-and-restores.md).
