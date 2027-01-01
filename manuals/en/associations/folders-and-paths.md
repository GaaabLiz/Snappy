# Manage associated folders

Each snapshot records one or more local folder associations. Snappy uses those paths when comparing captured files with the current local state and when installing a snapshot.

## Add or change a folder

1. In Catalogue, select the snapshot and choose **Edit**.
2. Open **Folders**.
3. Use **Add folder** to choose a local directory. **Add starred folder** can select a configured favorite.
4. Review the full path and remove entries that do not belong to this snapshot.
5. Save the changes.

The application rejects missing or invalid folders when they are selected for a new association. A path can become unavailable later if a drive is disconnected, a share is offline, or permissions change. Availability warnings identify the paths that need attention.

Before install, confirm that associations point to the intended destinations. An association is metadata about where a folder belongs; it does not guarantee that the path is currently mounted or writable. See [installation](../snapshots/install.md) and [copy options](copy-options.md).
