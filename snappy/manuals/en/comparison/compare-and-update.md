# Compare a snapshot with local folders

**Update / Compare** reports how the stored snapshot differs from its associated local folders. It groups changes into **Added files**, **Modified files**, and **Removed files**.

1. In Catalogue, right-click the snapshot and choose **Update / Compare**.
2. Read the local and snapshot paths shown at the top. Resolve any folder comparison warning before interpreting the report as complete.
3. Open each change tab and review its file paths and sizes.
4. On **Modified files**, select a row and choose **View file differences** or double-click it to inspect text changes when supported.
5. Choose **Update with local** only when the current local folders are the version you want stored in the snapshot. Otherwise close the dialog without updating.

Updating with local files changes the stored snapshot to match the available local source data. The pre-update backup setting can preserve the previous snapshot and existing local folders before the update. A comparison warning means a folder could not be checked; fix that path or permission and run the comparison again.

This operation is distinct from [integrity verification](../snapshots/integrity-and-archives.md), which checks the stored data without comparing local folders.
