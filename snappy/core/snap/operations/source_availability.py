"""Probe the directories associated with stored snapshots on this computer."""

from collections.abc import Callable, Iterable
from functools import cache
from os import scandir
from pathlib import Path
from platform import system

from snappy.core.snap.domain import Snapshot


def inspect_source_folders(
    snapshots: Iterable[Snapshot],
    get_client_paths: Callable[[str], dict[str, Path]] | None,
) -> tuple[list[dict], int]:
    """Return source-folder issues and the number of folders checked."""

    @cache
    def probe(path: Path) -> str | None:
        """Return the availability status of a directory, caching repeated probes."""
        try:
            with scandir(path) as entries:
                next(entries, None)
        except FileNotFoundError:
            return "missing"
        except NotADirectoryError:
            return "not_directory"
        except OSError:
            return "inaccessible"
        return None

    issues = []
    checked = 0
    current_platform = system()
    for snapshot in sorted(snapshots, key=lambda item: item.id):
        mappings = get_client_paths(snapshot.id) if get_client_paths is not None else None
        for folder in sorted(snapshot.directories, key=lambda item: item.folder_id):
            checked += 1
            path = None
            if mappings is not None:
                path = mappings.get(folder.folder_id)
                status = probe(path) if path is not None else "unmapped"
            elif snapshot.os_created != current_platform:
                status = "incompatible_platform"
            else:
                path = Path(folder.original_path)
                status = probe(path)
            if status is not None:
                issues.append(
                    {
                        "snapshot_id": snapshot.id,
                        "folder_id": folder.folder_id,
                        "path": str(path) if path is not None else None,
                        "status": status,
                    }
                )
    return issues, checked
