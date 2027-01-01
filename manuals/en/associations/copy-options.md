# Choose copy and metadata options

Snapshot copy behavior is controlled in **Settings → Snapshots → Advanced**.

- **Copy strategy · Standard** uses the normal sequential copy implementation.
- **Copy strategy · Verified** retries when the source changes during copying. Use it when source files may be changing while Snappy captures them.
- **Metadata to preserve · Basic** preserves the basic filesystem metadata supported by the copy operation.
- **Metadata to preserve · Extended** also preserves additional filesystem metadata where the operating system and destination support it.
- **Clear attached folders before installation** removes destination contents before copying the snapshot. Review this setting before every install.
- **Grant Everyone full control** is a Windows permission option. Enable it only when the permissions change is intended for that computer.

The available metadata and permissions depend on the filesystem and operating system. If an install or copy fails, check access rights and free space at both source and destination, then read the operation error. Do not assume a successful copy preserves metadata the target filesystem cannot represent.
