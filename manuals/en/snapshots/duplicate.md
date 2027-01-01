# Duplicate a snapshot

Duplicate a snapshot when you want a separate configuration that starts from existing data. The row action provides three source choices:

- **With captured snapshot folders** copies the files already stored in the snapshot.
- **With current local folders** captures the contents currently present in the associated local folders.
- **With current local folders (manual)** lets you choose the local source folders for the duplicate.

1. In Catalogue, right-click the source snapshot and open **Duplicate**.
2. Choose the source that matches the state you want to copy.
3. In the create form, give the new snapshot a distinct name and review its metadata and folders.
4. Confirm **CREATE SNAPSHOT** and wait for completion.

The duplicate is a new catalogue entry; edits to it do not rename the source entry. The current-local choices depend on the associated paths being available and readable. Inspect the new row and run **Verify integrity** after creation if you need to check its stored contents.
