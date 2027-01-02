"""Check whether saved snapshot content is empty or inaccessible."""

import os
import stat

from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.core.snap.storage.context import SnapshotStorage
from snappy.core.snap.storage.tree import iter_files_strict


def stored_content_issue(storage: SnapshotStorage) -> dict | None:
    """Return an issue if stored content is empty or cannot be read."""
    snapshot_id = storage.snapshot.id
    folder_id = None
    has_files = False
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        storage.root_path()
        for folder in storage.snapshot.directories:
            folder_id = folder.folder_id
            for path in iter_files_strict(storage.child_path(folder.directory_name)):
                with os.fdopen(AtomicFile.open_file(path, flags), "rb") as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise ValueError("Stored file type changed.")
                    stream.read(1)
                has_files = True
    except (OSError, ValueError) as error:
        return {
            "snapshot_id": snapshot_id,
            "folder_id": folder_id,
            "status": "unavailable",
            "reason": "missing_content"
            if isinstance(error, FileNotFoundError)
            else "unreadable_content",
        }
    if not has_files:
        return {"snapshot_id": snapshot_id, "status": "empty"}
    return None
