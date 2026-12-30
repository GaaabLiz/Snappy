"""Filesystem identities captured when listing folders for removal."""

from pathlib import Path


def directory_identity(path: Path) -> tuple[int, int, float | None]:
    """Identify a directory across renames and detect replacement at its former path."""
    info = path.lstat()
    return info.st_dev, info.st_ino, getattr(info, "st_birthtime", None)


class RemovalPaths(list[Path]):
    """Paths for display with the identities bound to their confirmation."""

    def __init__(self, targets):
        """Capture destinations paired with optional installed-copy generation IDs."""
        self.entries = tuple(
            (path, directory_identity(path), generation) for path, generation in targets
        )
        super().__init__(path for path, _, _ in self.entries)

    def verify(self, current: "RemovalPaths") -> None:
        """Reject a changed destination or installation generation."""
        if self.entries != current.entries:
            raise ValueError("The installed folders changed. Review the list and try again.")
