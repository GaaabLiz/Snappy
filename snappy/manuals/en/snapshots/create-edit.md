# Create and edit a snapshot

Use the Catalogue's **Create snapshot** action to capture local folders. Use **Edit** on an existing row to update its details or folder associations. The edit screen has **Details** and **Folders** sections.

## Create

1. Choose **Create snapshot** in Catalogue.
2. Enter a name, then optionally set description, author, tags, and custom data.
3. In **Folders**, add the local folders to capture. Check each full path and remove any entry that should not be included.
4. Select **CREATE SNAPSHOT** and wait for completion.

At least one folder association is required. A blank name or invalid folder entry is rejected before the snapshot is created. If an operation fails partway, read the reported error and check the application logs before trying again.

## Edit

1. Select the intended row and choose **Edit**.
2. Update the details or folder list.
3. Confirm the save action and wait for the operation to finish.

Changing a folder association changes where later local comparisons and installs look. Verify the destination paths after editing. Snappy can make a pre-edit backup when that option is enabled under **Settings → Backups**. For a copy with a separate identity, use [Duplicate](duplicate.md).
