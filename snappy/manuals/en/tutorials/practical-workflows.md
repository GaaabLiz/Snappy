# Practical workflows

## Preserve and compare a working configuration

1. Create a snapshot of the project folders you want to preserve.
2. Name it for a concrete state, such as a toolchain or environment change, and assign useful tags.
3. Make local changes. Before committing them to the snapshot, open **Update / Compare**.
4. Review added, modified, and removed files. Double-click a modified text file to inspect its differences.
5. Choose **Update with local** only if the local state is the new version to keep.

## Return to an earlier state

1. Confirm the snapshot's associated folders and that important current work has a separate copy.
2. Review **Clear attached folders before installation** and the pre-install backup setting.
3. Install the selected snapshot and inspect the resulting local folders.
4. If you need a saved recovery copy, check Backups for the pre-install archive.

## Automate a repeatable change

1. Create a script with a manual trigger while you are learning its behavior.
2. Add the smallest necessary action, such as a text replacement or an INI/JSON value update.
3. Use a disposable file and run the script from Scripts.
4. Check the output and execution history. Add more nodes only after the first step behaves as expected.
5. Review the destination, backup settings, and command dependencies before enabling an automatic trigger.

For movement between machines, use the [transfer workflow](move-between-computers.md).
