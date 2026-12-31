# Troubleshoot common problems

## Catalogue or snapshot is unavailable

Open **Catalogue** and check for a partial-load warning. Choose **View details** to identify the failing snapshot path and error. Confirm that the catalogue directory is mounted, readable, and not being modified by another process. Correct permissions or the catalogue path in **Settings → Snapshots**, then refresh with F5.

## A folder cannot be compared or installed

Open the snapshot's **Edit → Folders** and check the full local path. Confirm the drive or share is available and that the current user can read or write it. Run the comparison again after correcting the association. Before installation, confirm the destination and clear-before-install setting; do not retry an uncertain destructive operation without first checking what completed.

## Integrity verification fails

Do not install the affected snapshot. Keep the error details and check whether a known-good exported archive or backup exists. Restore or import a known-good copy only after reviewing its source and destination.

## A backup is missing or restore fails

Check the backup path and available space under **Settings → Backups**. Filter by snapshot and type, then confirm the archive still exists. During restore, review the preview for destinations to create or replace. Use **Recover in another folder** for an associated-folder backup when you want to inspect or recover elsewhere.

## Search returns no matches

Confirm the selected snapshot scope, target, query type, and extension list. For hidden files, enable **Include hidden items**. A regex can time out or exceed the total search duration; simplify it or narrow the scope. A content search cannot return a match from a file excluded by its extension filter.

## Script or repository fails

Check the first failed node and its referenced file, command ID, executable, shell, snapshot, or destination. Confirm Git is available in **Settings → Scripts → External tools** and that the remote repository is reachable. Review **Scripts → History** to see completed steps; a failed run may have already performed earlier actions.

## MCP client cannot connect

Confirm the server switch is enabled, use the displayed endpoint and port, and send the current bearer token. Recreating a token for the same name invalidates the previous one. Check the MCP page for listener status and request errors.

For update failures, verify network access to GitHub Releases and use **Settings → Information → Check now**. For additional diagnosis, inspect the application log in Snappy's working folder and include the relevant error, platform, Snappy version, and steps when reporting a problem. Remove tokens and private paths before sharing logs.
