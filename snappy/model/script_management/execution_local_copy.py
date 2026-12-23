"""Stage local file replacements and publish verified folder backup archives."""

import os
import shutil
import stat
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
from uuid import uuid4

from pylizlib.core.os.archives.zip.publication import write_verified_zip
from pylizlib.core.os.archives.zip.validation import validate_zip_archive
from pylizlib.core.os.filesystem.durability import rename_and_sync
from pylizlib.core.os.filesystem.locking import FileLock
from pylizlib.core.os.filesystem.tree import iter_tree_entry_stats_strict
from pylizlib.core.os.paths.safety import assert_no_link_components, is_critical_system_path

from snappy.model.script_management.execution_file_action import FileActionCancelled
from snappy.model.script_management.local_path_rules import relative_entry_parts


@dataclass(frozen=True)
class LocalReplacementResult:
    path: Path
    recovery_path: Path | None = None


@dataclass(frozen=True)
class LocalBackupResult:
    source: Path
    archive: Path | None


def _absolute_path(value):
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Use an absolute local path without parent traversal")
    if getattr(os.path, "isreserved", lambda _: False)(path):
        raise ValueError("The path contains a reserved name")
    assert_no_link_components(path)
    return path.resolve()


def _within(path, root):
    if path.is_relative_to(root):
        return True
    expected = _stat(root)
    return expected is not None and any(
        _entry_identity(parent, expected) for parent in (path, *path.parents)
    )


def _overlap(first, second):
    return _within(first, second) or _within(second, first)


def _require_safe_destination(path, protected):
    assert_no_link_components(path)
    if is_critical_system_path(path) or any(_overlap(path, entry) for entry in protected):
        raise ValueError(f"The destination is protected: {path}")


def _lock(path, locks):
    key = sha256(os.fsencode(os.path.normcase(str(path)).casefold())).hexdigest()
    return FileLock(locks / f"local-tree-{key}.lock")


def _check_stop(task):
    if task.is_cancelled:
        raise FileActionCancelled("Local file action cancelled before publication")


def _stat(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def _entry_identity(path, expected):
    current = _stat(path)
    if expected is None or current is None:
        return expected is current
    return os.path.samestat(current, expected)


def _unchanged(path, previous):
    current = _stat(path)
    return (
        current is not None
        and os.path.samestat(current, previous)
        and (current.st_size, current.st_mtime_ns, current.st_ctime_ns)
        == (previous.st_size, previous.st_mtime_ns, previous.st_ctime_ns)
    )


def _tree_entries(root, task):
    device = root.lstat().st_dev

    def check(path, metadata):
        _check_stop(task)
        if not (stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode)):
            raise ValueError(f"Unsupported filesystem entry: {path}")
        if path != root and (
            metadata.st_dev != device or (stat.S_ISDIR(metadata.st_mode) and path.is_mount())
        ):
            raise ValueError(f"Folder contains a mount point: {path}")
        return True

    return iter_tree_entry_stats_strict(root, entry_filter=check)


def _copy_entry(source, target, task):
    assert_no_link_components(source)
    mode = source.lstat().st_mode
    if stat.S_ISREG(mode):
        _check_stop(task)
        shutil.copy2(source, target, follow_symlinks=False)
        assert_no_link_components(target)
    elif stat.S_ISDIR(mode):
        target.mkdir()
        for path, metadata in _tree_entries(source, task):
            _check_stop(task)
            assert_no_link_components(path)
            output = target / path.relative_to(source)
            if stat.S_ISDIR(metadata.st_mode):
                output.mkdir()
            else:
                shutil.copy2(path, output, follow_symlinks=False)
                assert_no_link_components(output)
    else:
        raise ValueError("The source must be a regular file or folder")


def _check_existing_tree(target, original, task):
    if original is None:
        return
    if target.is_mount():
        raise ValueError("A mount point cannot be replaced")
    if stat.S_ISDIR(original.st_mode):
        for _ in _tree_entries(target, task):
            pass


def run_local_replacement(action, task, *, protected, locks):
    """Replace one selected entry in full, staging beside its final destination."""
    base = _absolute_path(action.source_directory)
    source = _absolute_path(base.joinpath(*relative_entry_parts(action.relative_path)))
    source.stat()
    target = _absolute_path(action.destination)
    if not source.is_relative_to(base) or _overlap(source, target):
        raise ValueError("The source and destination must be separate")
    if not target.parent.is_dir():
        raise ValueError("Choose a destination inside an existing folder")
    protected = tuple(Path(path).resolve() for path in protected)
    _require_safe_destination(target, protected)
    with _lock(target, locks):
        _check_stop(task)
        _require_safe_destination(target, protected)
        original = _stat(target)
        assert_no_link_components(source)
        if original and stat.S_IFMT(original.st_mode) != stat.S_IFMT(source.lstat().st_mode):
            raise ValueError("The existing destination must be the same kind as the source")
        _check_existing_tree(target, original, task)
        stage = Path(mkdtemp(prefix=".snappy-copy-", dir=target.parent))
        replacement, previous = stage / "replacement", stage / "previous"
        keep_stage = False
        committed = False
        recovery_path = None
        try:
            _copy_entry(source, replacement, task)
            _check_stop(task)
            _require_safe_destination(target, protected)
            if not _entry_identity(target, original):
                raise ValueError("The destination changed while preparing the copy")
            staged = replacement.lstat()
            try:
                if original is not None:
                    rename_and_sync(target, previous, exclusive=True)
                rename_and_sync(replacement, target, exclusive=True)
                committed = True
            except BaseException:
                try:
                    _require_safe_destination(target, protected)
                    if _entry_identity(target, staged):
                        rename_and_sync(target, replacement, exclusive=True)
                    if _entry_identity(previous, original) and original is not None:
                        rename_and_sync(previous, target, exclusive=True)
                except Exception as error:
                    keep_stage = True
                    raise OSError(
                        f"Could not restore the previous destination. Recovery files: {stage}"
                    ) from error
                raise
        finally:
            if not keep_stage:
                try:
                    shutil.rmtree(stage)
                except OSError:
                    if committed and previous.exists():
                        recovery_path = previous
    return LocalReplacementResult(target, recovery_path)


def run_local_backup(action, task, *, protected, locks):
    """Store a verified ZIP with its original folder name as the root entry."""
    source = _absolute_path(action.local_folder)
    destination = _absolute_path(action.backup_directory)
    if _within(destination, source):
        raise ValueError("Choose a backup directory outside the source folder")
    if not destination.is_dir():
        raise ValueError("Choose an existing backup directory")
    protected = tuple(Path(path).resolve() for path in protected)
    if is_critical_system_path(destination):
        raise ValueError("Choose a non-system backup directory")
    archive = destination / f"{source.name}-{uuid4().hex[:12]}.zip"
    _require_safe_destination(archive, protected)
    with _lock(source, locks):
        _check_stop(task)
        assert_no_link_components(source)
        source_stat = _stat(source)
        if source_stat is None:
            return LocalBackupResult(source, None)
        if not stat.S_ISDIR(source_stat.st_mode):
            raise ValueError("The local backup source must be a folder")
        tree = {source: source_stat, **dict(_tree_entries(source, task))}
        entries = [(path, Path(source.name) / path.relative_to(source)) for path in tree]
        queued = iter(tree)

        def check_member(_message):
            _check_stop(task)
            path = next(queued)
            assert_no_link_components(path)
            if not _unchanged(path, tree[path]):
                raise ValueError(f"Backup source changed while archiving: {path}")

        assert_no_link_components(destination)
        stage = Path(mkdtemp(prefix=".snappy-backup-", dir=destination))
        try:
            staged = stage / "backup.zip"
            write_verified_zip(
                staged,
                entries,
                message_callback=check_member,
                validate=validate_zip_archive,
            )
            _check_stop(task)
            _require_safe_destination(archive, protected)
            for path, before in tree.items():
                _check_stop(task)
                assert_no_link_components(path)
                if not _unchanged(path, before):
                    raise ValueError(f"Backup source changed while archiving: {path}")
            rename_and_sync(staged, archive, exclusive=True)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    return LocalBackupResult(source, archive)
