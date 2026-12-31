# Move a snapshot between computers

Export the captured snapshot when the goal is to transfer the saved state. Export associated folders when the goal is to transfer the current local folder contents. These exports do not include every application setting, script, favorite, or credential.

1. On the source computer, open **Catalogue**, right-click the intended snapshot, and choose **Export → Snapshot (.zip)**.
2. Copy the archive to the destination computer using a trusted transfer method.
3. On the destination, choose a catalogue path in **Settings → Snapshots** and open **Catalogue options → Import → Import snapshot**.
4. After import, edit the snapshot's **Folders** associations to point to valid local destinations on this computer.
5. Run **Verify integrity** on the imported snapshot.
6. If you plan to install it, review the exact destinations and preserve any current local work first.

Associated paths from the source computer may not exist on the destination. Importing the snapshot does not recreate or map those directories automatically. Use the same tags and naming conventions if you want to find transferred entries consistently.
