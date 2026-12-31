# Install a snapshot

Installing a snapshot copies its captured contents to its associated local folders. Installation can replace local files and, when configured, clear destination folders before copying.

> [!WARNING]
> Confirm every associated destination before starting. Keep a separate copy of important local work. Snappy's pre-install backup is configurable and should not be treated as a substitute for checking the destination.

## Procedure

1. In **Catalogue**, select the intended snapshot and use **Install**.
2. Review the snapshot identity and destination folders in the confirmation flow.
3. Check the **Clear attached folders before installation** setting. When enabled, destination contents are cleared before the captured files are copied.
4. Confirm the operation and monitor its progress.
5. After completion, inspect the local folders and the snapshot's installation status.

Snappy can use either a **Standard** copy strategy or a **Verified** strategy. Verified copies retry when a source changes during copying. The metadata mode controls whether basic or extended filesystem metadata is preserved where supported. These options are under **Settings → Snapshots**.

If a destination is missing or inaccessible, correct the association or permissions and retry. If installation reports an error, inspect the operation message and application log. A configured pre-install backup can be reviewed from **Backups**.
