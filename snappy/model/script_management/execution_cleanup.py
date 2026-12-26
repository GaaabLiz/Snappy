"""Remove expired, explicitly managed execution directories conservatively."""

import os
import re
import shutil
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain.script_definitions import ExecutionStatus
from snappy.model.script_management.execution_directory import working_directories_overlap
from snappy.model.script_management.execution_history import ExecutionHistory


@dataclass(frozen=True)
class CleanupReport:
    """Run IDs removed and skipped with their reason; no file contents are logged."""

    removed: tuple[str, ...]
    skipped: tuple[tuple[str, str], ...]


def _is_windows() -> bool:
    return os.name == "nt"


def _is_reparse_point(info) -> bool:
    """Recognize symbolic links and Windows reparse-backed directory entries."""
    if stat.S_ISLNK(info.st_mode):
        return True
    reparse_attribute = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(getattr(info, "st_file_attributes", 0) & reparse_attribute)


def _contains_reparse_points(path: Path) -> bool:
    """Refuse path-based cleanup when any descendant redirects filesystem access."""
    pending = [Path(path)]
    while pending:
        entry = pending.pop()
        info = entry.lstat()
        if _is_reparse_point(info):
            return True
        if stat.S_ISDIR(info.st_mode):
            with os.scandir(entry) as children:
                pending.extend(Path(child.path) for child in children)
    return False


def clean_expired_directories(
    history: ExecutionHistory,
    root: Path,
    *,
    retention_days: int = 30,
    recovery_safe: Callable[[str, Path], bool],
    protected: tuple[Path, ...] = (),
    now: datetime | None = None,
) -> CleanupReport:
    """Remove expired managed directories only when recovery is explicitly safe.

    Custom directories, active runs, unknown markers, protected paths and runs
    with recovery material are retained. The caller decides recovery safety;
    it must not return True when recovery state is unknown.
    """
    if type(retention_days) is not int or retention_days < 1:
        raise ValueError("Retention must be a positive number of days")
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Current time must be timezone aware")
    root = Path(root).absolute()
    assert_no_link_components(root)
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Execution root must be a directory")
    protected_paths = tuple(Path(path).resolve(strict=False) for path in protected)
    windows = _is_windows()
    removed, skipped = [], []
    for entry in history.iter_maintenance_entries(
        managed_only=True, finished_before=now - timedelta(days=retention_days)
    ):
        if (
            not entry.managed_directory
            or entry.status == ExecutionStatus.RUNNING.value
            or not entry.finished_at
        ):
            continue
        try:
            finished = datetime.fromisoformat(entry.finished_at)
            if finished.utcoffset() is None:
                raise ValueError("Invalid completion timestamp")
            if finished > now - timedelta(days=retention_days):
                continue
            if not re.fullmatch(r"[0-9a-f]{32}", entry.id):
                raise ValueError("Invalid run ID")
            candidate = root / entry.id
            if Path(entry.working_directory) != candidate:
                raise ValueError("Stored directory does not match the managed location")
            assert_no_link_components(candidate)
            try:
                candidate_info = candidate.lstat()
            except FileNotFoundError:
                candidate_info = None
            if windows and candidate_info is not None and _is_reparse_point(candidate_info):
                skipped.append((entry.id, "reparse_point"))
                continue
            if candidate_info is None:
                lock = FileLock(history._lock_path(entry.id), create_mode=None)
                with lock:
                    assert_no_link_components(candidate)
                    try:
                        candidate.lstat()
                    except FileNotFoundError:
                        with history._connect() as connection:
                            connection.execute(
                                "UPDATE script_runs SET managed_directory = 0 "
                                "WHERE id = ? AND managed_directory = 1 "
                                "AND working_directory = ? AND status != ?",
                                (
                                    entry.id,
                                    str(candidate),
                                    ExecutionStatus.RUNNING.value,
                                ),
                            )
                continue
            if not candidate.is_dir():
                raise ValueError("Managed entry is not a directory")
            if any(
                candidate == path
                or candidate.is_relative_to(path)
                or path.is_relative_to(candidate)
                for path in protected_paths
            ):
                raise ValueError("Directory overlaps a protected location")
            marker = candidate / ".snappy-execution"
            assert_no_link_components(marker)
            if AtomicFile.read_bytes(marker) != (entry.id + "\n").encode("ascii"):
                raise ValueError("Managed directory marker does not match")
            if not recovery_safe(entry.id, candidate):
                skipped.append((entry.id, "recovery_required"))
                continue
            if not windows and (
                not shutil.rmtree.avoids_symlink_attacks or not hasattr(os, "O_DIRECTORY")
            ):
                skipped.append((entry.id, "safe_cleanup_unavailable"))
                continue
            lock = FileLock(history._lock_path(entry.id), create_mode=None)
            with lock:
                assert_no_link_components(root)
                assert_no_link_components(candidate)
                assert_no_link_components(marker)
                if AtomicFile.read_bytes(marker) != (entry.id + "\n").encode("ascii"):
                    raise ValueError("Managed directory marker changed")
                if not recovery_safe(entry.id, candidate):
                    skipped.append((entry.id, "recovery_required"))
                    continue
                if any(
                    working_directories_overlap(candidate, path)
                    for path in history.iter_running_working_directories()
                ):
                    skipped.append((entry.id, "active"))
                    continue
                if windows:
                    if not os.path.samestat(candidate_info, candidate.lstat()):
                        raise ValueError("Managed directory changed")
                    if _contains_reparse_points(candidate):
                        skipped.append((entry.id, "reparse_point"))
                        continue
                    shutil.rmtree(candidate)
                else:
                    descriptor = os.open(
                        root, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
                    )
                    try:
                        if not os.path.samestat(root.stat(), os.fstat(descriptor)):
                            raise ValueError("Execution root changed")
                        shutil.rmtree(entry.id, dir_fd=descriptor)
                    finally:
                        os.close(descriptor)
                with history._connect() as connection:
                    connection.execute(
                        "UPDATE script_runs SET managed_directory = 0 "
                        "WHERE id = ? AND managed_directory = 1 "
                        "AND working_directory = ? AND status != ?",
                        (entry.id, str(candidate), ExecutionStatus.RUNNING.value),
                    )
            removed.append(entry.id)
        except FileLockBusyError:
            skipped.append((entry.id, "active"))
        except (OSError, ValueError) as error:
            skipped.append((entry.id, type(error).__name__))
    return CleanupReport(tuple(removed), tuple(skipped))
