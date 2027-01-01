# Set up Snappy for the first time

Choose where Snappy stores its catalogue and confirm the folders you plan to manage before creating a snapshot. The application stores its settings separately from the catalogue.

## Choose a catalogue location

1. Open **Settings** from the dashboard navigation.
2. Select the **Snapshots** tab and find **Catalogue path**.
3. Choose a local directory with enough free space for the captured files.
4. Return to **Catalogue** and allow the list to refresh.

If the directory is on a removable or shared drive, make sure it is available whenever you open Snappy. A missing directory can prevent snapshots from loading. The catalogue can use a configured remote filesystem, but availability and access permissions still depend on that filesystem.

## Set up organization and safety

In **Settings → Snapshots**, create tags you intend to reuse and define custom data fields if you need additional metadata. In **Settings → Backups**, review the backup directory and the pre-operation switches. The default configuration enables backups before installation, update, and deletion; pre-edit backup is disabled. A backup can require additional disk space.

In **Settings → Application**, choose the language, theme, interface scale, and startup screen. Language, theme, and scale changes ask for an application restart or take effect on the next launch as described by the setting.

## Check the result

The **Catalogue** page should open without a partial-load warning. If it reports unreadable snapshots, open **View details** and use the listed path and error to diagnose the problem. See [catalogue troubleshooting](../troubleshooting/troubleshoot.md).
