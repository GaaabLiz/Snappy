"""Platform-aware removal of explicitly managed execution trees."""

import os
import shutil
import stat
from pathlib import Path

from pylizlib.core.os.paths.safety import assert_no_link_components


class ReparsePointError(ValueError):
    """A managed tree contains a path component that can redirect deletion."""


def is_reparse_point(info) -> bool:
    """Recognize symbolic links and Windows reparse-backed directory entries."""
    if stat.S_ISLNK(info.st_mode):
        return True
    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(getattr(info, "st_file_attributes", 0) & reparse_attribute)


def contains_reparse_points(path: Path) -> bool:
    """Return whether any entry in a tree is a symlink, junction or reparse point."""
    pending = [Path(path)]
    while pending:
        entry = pending.pop()
        info = entry.lstat()
        if is_reparse_point(info):
            return True
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(entry) as children:
                pending.extend(Path(child.path) for child in children)
    return False


def remove_directory_tree(path: Path, *, windows: bool) -> None:
    """Remove a directory tree after applying the platform's supported safeguards.

    Args:
        path (Path): Exact directory tree to remove.
        windows (bool): Whether to use Windows path-based deletion safeguards.

    Returns:
        None: After the directory tree has been removed.

    Raises:
        ReparsePointError: A Windows tree contains an entry that can redirect traversal.
        OSError: Deletion fails or POSIX cannot provide symlink-resistant removal.
        ValueError: A path component is a symlink or junction.
    """
    path = Path(path)
    assert_no_link_components(path)
    if windows:
        if contains_reparse_points(path):
            raise ReparsePointError(f"Managed tree contains a reparse point: {path}")
    elif not shutil.rmtree.avoids_symlink_attacks or not hasattr(os, "O_DIRECTORY"):
        raise OSError("Safe managed tree cleanup is unavailable on this platform")
    shutil.rmtree(path)
