# What Snappy does

Snappy records named snapshots of selected local folders. A snapshot contains a captured copy of the selected entries and metadata such as its name, description, author, tags, and folder associations. You can compare the captured files with the current folders, update a snapshot from local files, and install a captured state back into its associated locations.

Snappy keeps snapshots in a **catalogue**. The catalogue is a local directory that contains the snapshot data and metadata. A **backup** is a separate safety copy made by a backup operation. A snapshot is the state you choose and manage; a backup is a recovery copy created before or during a backup workflow.

Use snapshots when you want to switch between known folder states or preserve a named configuration. Use backups when you need an additional copy of snapshot data or local folders. A snapshot install can replace files in associated folders, so review the destination folders and keep an independent copy of important work before proceeding.

## The usual cycle

1. Choose a catalogue location in **Settings → Snapshots**.
2. Create a snapshot from the folders you want to capture.
3. Give it a clear name and useful tags or description.
4. Use **Update / Compare** to inspect local changes before updating the captured state.
5. Install a snapshot only after checking its associated folders and the install options.

Start with [the first setup](first-run.md), then create [your first snapshot](first-snapshot.md). For the exact screens and controls, see [the catalogue](../catalogue/catalogue.md).
