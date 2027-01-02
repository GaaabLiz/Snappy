"""Compare two managed backup archives without extracting them."""

import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path
from time import monotonic
from typing import Any
from zipfile import BadZipFile, ZipFile, ZipInfo

from pylizlib.core.data.text.encoding import decode_text_or_none
from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.core.snap.domain import SnapshotSettings, validate_directory_component
from snappy.core.snap.operations.backup.inspection import BackupArchiveInspector
from snappy.core.snap.storage.archives import validate_zip_archive
from snappy.core.snap.storage.archives.manifest import BACKUP_MANIFEST_NAME

_READ_SIZE = 256 * 1024
_MAX_MANIFEST_BYTES = 16 * 1024 * 1024
_MAX_DIFF_INPUT_BYTES = 64 * 1024
_MAX_DIFF_LINES = 2_000
_MAX_DIFF_CHARS = 4_000
_SCAN_SECONDS = 30


@dataclass(frozen=True)
class BackupContents:
    """Hold an open archive and its files indexed by association and path."""

    archive: ZipFile
    snapshot_id: str | None
    files: dict[tuple[str, str], ZipInfo]


class BackupComparison:
    """Compare file data by stable association ID and path below the association."""

    def __init__(self, settings: SnapshotSettings):
        """Store the configuration used to locate and validate backups."""
        self._settings = settings

    def compare(
        self, before: str, after: str, include_diff: bool, offset: int, limit: int
    ) -> dict[str, Any]:
        """Compare two backups and return a page of changes and total counts."""
        directory = self._settings.backup_path
        if directory is None:
            raise ValueError("Configure a backup directory in Snappy first.")
        paths = [
            directory / validate_directory_component(name, "Backup filename")
            for name in (before, after)
        ]
        deadline = monotonic() + _SCAN_SECONDS
        try:
            with self._open(paths[0]) as old, self._open(paths[1]) as new:
                counts = dict.fromkeys(("added", "removed", "modified"), 0)
                changes = []
                total = 0
                for folder_id, relative_path in sorted(old.files.keys() | new.files.keys()):
                    self._check_deadline(deadline)
                    key = (folder_id, relative_path)
                    previous, current = old.files.get(key), new.files.get(key)
                    if previous is None:
                        change = "added"
                    elif current is None:
                        change = "removed"
                    elif self._different(old.archive, new.archive, previous, current, deadline):
                        change = "modified"
                    else:
                        continue
                    counts[change] += 1
                    if offset <= total < offset + limit:
                        entry = {
                            "folder_id": folder_id,
                            "relative_path": relative_path,
                            "type": change,
                            "before_size": previous.file_size if previous is not None else None,
                            "after_size": current.file_size if current is not None else None,
                        }
                        if include_diff and previous is not None and current is not None:
                            entry.update(self._diff(old.archive, new.archive, previous, current))
                        changes.append(entry)
                    total += 1
                self._check_deadline(deadline)
                return {
                    "before_snapshot_id": old.snapshot_id,
                    "after_snapshot_id": new.snapshot_id,
                    "counts": counts,
                    "changes": changes,
                    "next_offset": offset + limit if offset + limit < total else None,
                }
        except TimeoutError:
            raise ValueError("The backup comparison exceeded its time limit.") from None
        except (BadZipFile, KeyError, OSError, RuntimeError, ValueError):
            raise ValueError(
                "Could not compare the backups. Check that both filenames identify readable "
                "Snappy archives in the configured backup folder."
            ) from None

    @staticmethod
    def _check_deadline(deadline: float) -> None:
        """Raise when the comparison has exceeded its time limit."""
        if monotonic() >= deadline:
            raise TimeoutError

    @contextmanager
    def _open(self, path: Path) -> Iterator[BackupContents]:
        """Validate and open a backup while checking its identity."""
        assert_no_link_components(path)
        # Observe both the open archive and its published directory entry.
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(AtomicFile.open_file(path, flags), "rb") as stream:
            observed = os.fstat(stream.fileno())
            if not stat.S_ISREG(observed.st_mode):
                raise ValueError("Expected a regular backup file.")
            self._check_identity(path, stream.fileno(), observed)
            validate_zip_archive(
                path,
                max_entries=self._settings.max_archive_entries,
                max_uncompressed_bytes=self._settings.max_archive_uncompressed_bytes,
            )
            self._check_identity(path, stream.fileno(), observed)
            with ZipFile(stream) as archive:
                if archive.getinfo(BACKUP_MANIFEST_NAME).file_size > _MAX_MANIFEST_BYTES:
                    raise ValueError("Backup manifest exceeds the comparison limit.")
                metadata = BackupArchiveInspector().read_open(archive, path)
                associations = {
                    item.directory_name: item.folder_id for item in metadata.associations
                }
                members = {member.filename: member for member in archive.infolist()}
                if any(f"{root}/" not in members for root in associations):
                    raise ValueError("Backup is missing an association directory.")
                files = {}
                for name, member in members.items():
                    root, separator, relative_path = name.partition("/")
                    if separator and root in associations and not member.is_dir():
                        files[associations[root], relative_path] = member
                yield BackupContents(archive, metadata.info.snapshot_id, files)
            self._check_identity(path, stream.fileno(), observed)

    @staticmethod
    def _check_identity(path: Path, fd: int, observed: os.stat_result) -> None:
        """Reject a backup that changed since it was opened."""

        def identity(info: os.stat_result) -> tuple[int, ...]:
            """Extract the fields reported consistently by path and descriptor stat."""
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

        current = os.fstat(fd)
        published = path.lstat()
        expected = identity(observed)
        # Windows lstat can report birth time as ctime, while fstat reports change time.
        same_timestamp = (
            published.st_birthtime_ns == observed.st_birthtime_ns
            if sys.platform == "win32"
            else published.st_ctime_ns == observed.st_ctime_ns
        )
        if (
            identity(current) != expected
            or current.st_ctime_ns != observed.st_ctime_ns
            or identity(published) != expected
            or not same_timestamp
        ):
            raise OSError("Backup changed during comparison.")

    @classmethod
    def _different(
        cls, old: ZipFile, new: ZipFile, previous: ZipInfo, current: ZipInfo, deadline: float
    ) -> bool:
        """Compare archive members, checking the deadline while reading."""
        if (previous.file_size, previous.CRC) != (current.file_size, current.CRC):
            return True
        with old.open(previous) as old_file, new.open(current) as new_file:
            while True:
                cls._check_deadline(deadline)
                old_data, new_data = old_file.read(_READ_SIZE), new_file.read(_READ_SIZE)
                if old_data != new_data:
                    return True
                if not old_data:
                    return False

    @staticmethod
    def _diff(old: ZipFile, new: ZipFile, previous: ZipInfo, current: ZipInfo) -> dict[str, Any]:
        """Return a bounded text diff or a status explaining its absence."""
        if max(previous.file_size, current.file_size) > _MAX_DIFF_INPUT_BYTES:
            return {"diff_status": "too_large"}
        before = decode_text_or_none(old.read(previous))
        after = decode_text_or_none(new.read(current))
        if before is None or after is None:
            return {"diff_status": "binary"}
        if before == after:
            return {"diff_status": "encoding_only"}
        before_lines, after_lines = (
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
        )
        if max(len(before_lines), len(after_lines)) > _MAX_DIFF_LINES:
            return {"diff_status": "too_large"}
        diff = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in unified_diff(before_lines, after_lines, fromfile="before", tofile="after")
        )
        return {
            "diff_status": "text",
            "diff": diff[:_MAX_DIFF_CHARS],
            "diff_truncated": len(diff) > _MAX_DIFF_CHARS,
        }
