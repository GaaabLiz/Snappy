# Import and export catalogue data

The Catalogue options menu separates importing a single snapshot from importing a catalogue. Exporting a catalogue creates a transfer of catalogue data; exporting a snapshot or its associated folders uses the selected snapshot's row menu.

## Import a snapshot or catalogue

1. Open **Catalogue options → Import**.
2. Choose **Import snapshot** to select a snapshot archive, or **Import catalogue** to select catalogue data.
3. Review any conflicts or confirmation shown by Snappy before continuing.
4. Wait for the import to complete, then inspect the resulting rows and any load warning.

## Export catalogue data

1. Open **Catalogue options → Export → Export catalogue**.
2. Choose the destination offered by the file dialog.
3. Keep the resulting archive in a location that can be reached from the destination computer.

For one row, choose **Export → Snapshot (.zip)** to export captured snapshot data or **Export → Associated folders (.zip)** to export the currently associated local folders. Those are different sources. An exported archive is not automatically a backup of the destination machine.

If an archive cannot be imported, check that it is intact, readable, and within the configured archive size and entry limits. See [archive and backup settings](../settings/snapshots-and-backups.md).
