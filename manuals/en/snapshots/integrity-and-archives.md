# Verify snapshot integrity and handle archives

Integrity verification checks the stored snapshot data. It does not compare the snapshot with current local folders. To inspect local changes, use [Update / Compare](../comparison/compare-and-update.md).

## Verify stored data

1. Right-click the snapshot in **Catalogue**.
2. Choose **Verify integrity**.
3. Wait for the result and read any reported missing or invalid content.

If verification fails, avoid installing the snapshot until you have a separate usable copy. Re-import a known-good archive when available, and retain the failing snapshot details for diagnosis.

## ZIP transfers and retained originals

Snappy offers ZIP export for the captured snapshot and for its associated local folders. Use the captured snapshot export to transfer the saved state; use associated-folder export to transfer the current local state. Import the resulting archive through **Catalogue options → Import**.

Some edit and removal flows can retain original copies. Open **Catalogue options → Retained original copies** to review them. Do not delete retained data until you understand which operation created it and no recovery workflow needs it.
