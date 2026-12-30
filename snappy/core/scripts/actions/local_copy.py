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

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.files import FileActionCancelled
from snappy.core.scripts.recovery.publication import reconcile_published_recovery
from snappy.core.scripts.recovery.tree_publication import (
    _descriptor_matches,
    capture_destination,
    publish_tree,
)
from snappy.core.scripts.recovery.tree_versions import (
    registered_tree_stage_identities,
    retained_tree_exclusion_entries,
    retained_tree_version,
)
from snappy.core.scripts.storage.paths import relative_entry_parts
from snappy.core.snap.storage.retained_originals import RetainedOriginalRegistry


@dataclass(frozen=True)
class LocalReplacementResult:
    path: Path
    recovery_path: Path | None = None
    recovery_warning: str | None = None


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


def _tree_entries(root, task, *, excluded_paths=(), recovery_entries=None):
    device = root.lstat().st_dev

    excluded = frozenset(Path(path).absolute() for path in excluded_paths)

    def check(path, metadata):
        _check_stop(task)
        if path in excluded:
            return False
        if recovery_entries is not None and path != root:
            exact_paths, stage_ids = recovery_entries
            identity = (metadata.st_dev, metadata.st_ino)
            if exact_paths.get(path) == identity:
                return False
            if stat.S_ISDIR(metadata.st_mode) and identity in stage_ids:
                return False
        if not (stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode)):
            raise ValueError(f"Unsupported filesystem entry: {path}")
        if path != root and (
            metadata.st_dev != device or (stat.S_ISDIR(metadata.st_mode) and path.is_mount())
        ):
            raise ValueError(f"Folder contains a mount point: {path}")
        return True

    return iter_tree_entry_stats_strict(root, entry_filter=check)


def _verified_retained_original_entries(
    source: Path, entries: tuple[tuple[Path, int, int], ...]
) -> tuple[tuple[Path, int, int], ...]:
    """Keep exact PylizLib retained paths below a local backup source."""
    verified = []
    for entry in entries:
        if not isinstance(entry, tuple) or len(entry) != 3:
            raise ValueError("A retained original must contain a path, device and inode")
        path, device, inode = entry
        path = Path(path)
        if not path.is_absolute() or ".." in path.parts:
            raise ValueError("A retained original path must be absolute and normalized")
        if type(device) is not int or device < 0 or type(inode) is not int or inode <= 0:
            raise ValueError("A retained original has an invalid filesystem identity")
        path = path.absolute()
        if path == source or not path.is_relative_to(source):
            continue
        info = _stat(path)
        if info is None or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            continue
        assert_no_link_components(path)
        if (info.st_dev, info.st_ino) == (device, inode):
            verified.append((path, device, inode))
    return tuple(verified)


def _check_retained_original_entries(entries: tuple[tuple[Path, int, int], ...]) -> None:
    """Reject publication if an excluded path was replaced during archiving."""
    for path, device, inode in entries:
        info = _stat(path)
        if info is not None and (info.st_dev, info.st_ino) != (device, inode):
            raise ValueError(f"A retained original changed while archiving: {path}")


def _source_inventory(root, task, recovery_entries):
    """Record every source entry before copying so later versions can be compared."""
    root_info = root.lstat()
    if not (stat.S_ISDIR(root_info.st_mode) or stat.S_ISREG(root_info.st_mode)):
        raise ValueError("The source must be a regular file or folder")
    inventory = {Path("."): root_info}
    if stat.S_ISDIR(root_info.st_mode):
        for path, metadata in _tree_entries(root, task, recovery_entries=recovery_entries):
            inventory[path.relative_to(root)] = metadata
    return inventory


def _require_source_unchanged(root, expected, task, recovery_entries):
    """Reject publication when the complete source inventory changed mid-copy."""
    current = _source_inventory(root, task, recovery_entries)
    if current.keys() != expected.keys():
        raise ValueError(f"Local replacement source changed while copying: {root}")
    for relative, before in expected.items():
        path = root if relative == Path(".") else root / relative
        _check_stop(task)
        assert_no_link_components(path)
        if not _unchanged(path, before):
            raise ValueError(f"Local replacement source changed while copying: {path}")


def _copy_regular_file(source, target, check_stop):
    """Copy one regular file in cancellable chunks, then preserve its metadata."""
    check_stop()
    assert_no_link_components(source)
    expected = source.lstat()
    if not stat.S_ISREG(expected.st_mode):
        raise ValueError(f"Unsupported filesystem entry: {source}")

    source_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    source_descriptor = os.open(source, source_flags)
    try:
        opened = os.fstat(source_descriptor)
        if not _descriptor_matches(expected, opened) or not _unchanged(source, expected):
            raise ValueError(f"Local replacement source changed while copying: {source}")
        target_flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_EXCL
            | getattr(os, "O_BINARY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        target_descriptor = os.open(target, target_flags, 0o600)
        try:
            with os.fdopen(source_descriptor, "rb", closefd=False) as source_stream:
                with os.fdopen(target_descriptor, "wb", closefd=False) as target_stream:
                    while True:
                        check_stop()
                        chunk = source_stream.read(1024 * 1024)
                        if not chunk:
                            break
                        target_stream.write(chunk)
                    target_stream.flush()
            check_stop()
            if not _unchanged(source, expected) or not _descriptor_matches(
                expected, os.fstat(source_descriptor)
            ):
                raise ValueError(f"Local replacement source changed while copying: {source}")
        finally:
            os.close(target_descriptor)
    finally:
        os.close(source_descriptor)

    check_stop()
    assert_no_link_components(source)
    shutil.copystat(source, target, follow_symlinks=False)
    assert_no_link_components(target)
    if not _unchanged(source, expected):
        raise ValueError(f"Local replacement source changed while copying: {source}")
    check_stop()


def _copy_entry(source, target, task, recovery_entries):
    assert_no_link_components(source)
    mode = source.lstat().st_mode
    if stat.S_ISREG(mode):
        _copy_regular_file(source, target, lambda: _check_stop(task))
    elif stat.S_ISDIR(mode):
        target.mkdir(mode=0o700)
        directories = [(source, target)]
        for path, metadata in _tree_entries(source, task, recovery_entries=recovery_entries):
            _check_stop(task)
            assert_no_link_components(path)
            output = target / path.relative_to(source)
            if stat.S_ISDIR(metadata.st_mode):
                output.mkdir(mode=0o700)
                directories.append((path, output))
            else:
                _copy_regular_file(path, output, lambda: _check_stop(task))
        for original, output in reversed(directories):
            shutil.copystat(original, output, follow_symlinks=False)
    else:
        raise ValueError("The source must be a regular file or folder")


def run_local_replacement(
    action,
    task,
    *,
    protected,
    locks,
    allow_kind_change=False,
    restore_recovery=False,
    publications=None,
):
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
        source_entries = retained_tree_exclusion_entries(locks)
        if source.is_dir():
            if publications is not None:
                source_entries += publications.retained_source_entries(source, reconcile=True)
            registry = RetainedOriginalRegistry(locks)
            if restore_recovery:
                source_entries += registry.nested_source_entries(source, previous_root=target)
            else:
                source_entries += _verified_retained_original_entries(
                    source, registry.active_source_entries()
                )
        recovery_entries = (
            {path: (device, inode) for path, device, inode in source_entries},
            registered_tree_stage_identities(locks) if restore_recovery else frozenset(),
        )
        source_inventory = _source_inventory(source, task, recovery_entries)
        if (
            original
            and not allow_kind_change
            and stat.S_IFMT(original.st_mode) != stat.S_IFMT(source.lstat().st_mode)
        ):
            raise ValueError("The existing destination must be the same kind as the source")
        expected = capture_destination(target, lambda: _check_stop(task))
        stage = Path(mkdtemp(prefix=".snappy-copy-", dir=target.parent))
        replacement, previous = stage / "replacement", stage / "previous"
        publishing = False
        recovery_path = None
        try:
            _copy_entry(source, replacement, task, recovery_entries)
            _require_source_unchanged(source, source_inventory, task, recovery_entries)
            _check_stop(task)
            _require_safe_destination(target, protected)
            if publications is not None:
                publications.retained_source_entries(target)
            publishing = True
            retained = publish_tree(
                stage,
                "copy",
                [(target.name, expected)],
                locks,
                lambda: _check_stop(task),
                move=rename_and_sync,
            )
            if retained is not None and previous.exists():
                recovery_path = previous
        finally:
            if not publishing:
                shutil.rmtree(stage, ignore_errors=True)
    return LocalReplacementResult(
        target, recovery_path, reconcile_published_recovery(publications, recovery_path)
    )


def restore_retained_tree_version(version_id, task, *, protected, locks, publications=None):
    """Publish one selected retained entry while retaining the current destination."""
    version = retained_tree_version(locks, version_id)
    if (
        version.status != "valid"
        or version.role != "previous"
        or version.destination is None
        or version.recovery_path is None
    ):
        raise ValueError("The selected previous version is unavailable")
    action = d.ReplaceLocalEntry(
        "restore-previous-version",
        "Restore previous version",
        source_directory=str(version.recovery_path.parent),
        relative_path=version.recovery_path.name,
        destination=str(version.destination),
    )
    return run_local_replacement(
        action,
        task,
        protected=protected,
        locks=locks,
        allow_kind_change=True,
        restore_recovery=True,
        publications=publications,
    )


def run_local_backup(
    action,
    task,
    *,
    protected,
    locks,
    retained_original_entries: tuple[tuple[Path, int, int], ...] = (),
    publications=None,
):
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
        if action.include_previous_versions:
            excluded = ()
            verified_retained_originals = ()
        else:
            if publications is not None:
                retained_original_entries += publications.retained_source_entries(
                    source, reconcile=True
                )
            verified_retained_originals = _verified_retained_original_entries(
                source, (*retained_tree_exclusion_entries(locks), *retained_original_entries)
            )
            excluded = tuple(path for path, _, _ in verified_retained_originals)
        excluded = tuple(
            path.absolute() for path in excluded if path != source and path.is_relative_to(source)
        )
        tree = {
            source: source_stat,
            **dict(_tree_entries(source, task, excluded_paths=excluded)),
        }
        entries = [(path, Path(source.name) / path.relative_to(source)) for path in tree]
        queued = iter(tree)

        def check_member(_message):
            _check_stop(task)
            path = next(queued)
            assert_no_link_components(path)
            if not _unchanged(path, tree[path]):
                raise ValueError(f"Backup source changed while archiving: {path}")

        def validate_archive(zip_path):
            validate_zip_archive(zip_path)

        assert_no_link_components(destination)
        stage = Path(mkdtemp(prefix=".snappy-backup-", dir=destination))
        try:
            staged = stage / "backup.zip"
            write_verified_zip(
                staged,
                entries,
                message_callback=check_member,
                validate=validate_archive,
            )
            _check_stop(task)
            _require_safe_destination(archive, protected)
            _check_retained_original_entries(verified_retained_originals)
            for path, before in tree.items():
                _check_stop(task)
                assert_no_link_components(path)
                if not _unchanged(path, before):
                    raise ValueError(f"Backup source changed while archiving: {path}")
            rename_and_sync(staged, archive, exclusive=True)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
    return LocalBackupResult(source, archive)
