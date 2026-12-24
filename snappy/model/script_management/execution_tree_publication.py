"""Recover interrupted local tree publications without replaying script actions."""

import hashlib
import json
import os
import shutil
import stat
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import rename_and_sync, sync_directory
from pylizlib.core.os.filesystem.locking import FileLockBusyError
from pylizlib.core.os.filesystem.tree import iter_tree_entry_stats_strict
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.repository_lock import repository_lock


def _identity(path):
    assert_no_link_components(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return [info.st_dev, info.st_ino]


def _version(info):
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def capture_destination(path, check_stop):
    """Capture identities, metadata and contents before staging a replacement."""
    check_stop()
    assert_no_link_components(path)
    try:
        root = path.lstat()
    except FileNotFoundError:
        return {}

    def inspect(entry, info):
        check_stop()
        if info.st_dev != root.st_dev or entry.is_mount():
            raise ValueError(f"Cannot replace a mount point: {entry}")
        if stat.S_ISDIR(info.st_mode):
            return True
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"Unsupported destination entry: {entry}")
        return True

    def capture(entry, info):
        inspect(entry, info)
        digest = None
        if stat.S_ISREG(info.st_mode):
            flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
            descriptor = AtomicFile.open_file(entry, flags)
            with os.fdopen(descriptor, "rb") as stream:
                if _version(os.fstat(stream.fileno())) != _version(info):
                    raise ValueError(f"Destination changed: {entry}")
                checksum = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    check_stop()
                    checksum.update(chunk)
                if _version(os.fstat(stream.fileno())) != _version(info):
                    raise ValueError(f"Destination changed: {entry}")
                digest = checksum.digest()
        if _version(entry.lstat()) != _version(info):
            raise ValueError(f"Destination changed: {entry}")
        return _version(info), digest

    entries = {Path("."): capture(path, root)}
    if stat.S_ISDIR(root.st_mode):
        for entry, info in iter_tree_entry_stats_strict(path, entry_filter=inspect):
            entries[entry.relative_to(path)] = capture(entry, info)
        if _version(path.lstat()) != _version(root):
            raise ValueError(f"Destination changed: {path}")
    return entries


def _check_destination(path, expected, check_stop, *, moved=False):
    current = capture_destination(path, check_stop)
    if moved and current and expected:
        # Moving the root can update its ctime on the same filesystem.
        version, digest = current[Path(".")]
        current[Path(".")] = (version[:-1] + expected[Path(".")][0][-1:], digest)
    if current != expected:
        raise ValueError(f"Destination changed while preparing publication: {path}")


def _paths(stage, kind, name):
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid tree publication entry")
    if kind == "copy":
        return stage / "replacement", stage.parent / name, stage / "previous"
    if kind == "zip":
        return stage / "extracted" / name, stage.parent / name, stage / "previous" / name
    raise ValueError("Invalid tree publication kind")


def _verify_stage(stage, record):
    if (
        not stage.is_absolute()
        or ".." in stage.parts
        or not stage.name.startswith(f".snappy-{record['kind']}-")
        or _identity(stage.parent) != record["parent"]
        or _identity(stage) != record["stage_identity"]
    ):
        raise ValueError(f"Tree publication workspace changed: {stage}")


def _rollback(stage, record, move):
    _verify_stage(stage, record)
    conflicts = []
    for name, original, staged in reversed(record["entries"]):
        try:
            replacement, target, previous = _paths(stage, record["kind"], name)
            current, saved, pending = map(_identity, (target, previous, replacement))
            if current == staged and pending is None and saved == original:
                move(target, replacement, exclusive=True)
                current, pending = None, staged
            if current is None and original is not None and saved == original and pending == staged:
                move(previous, target, exclusive=True)
                current, saved = original, None
            if current != original or saved is not None or pending != staged:
                raise OSError(f"Cannot safely restore {target}; recovery files: {stage}")
        except (OSError, ValueError) as error:
            conflicts.append(error)
    if conflicts:
        raise OSError(f"Could not finish rollback; recovery files: {stage}") from conflicts[0]


def _remove_journal(journal):
    AtomicFile.previous_path(journal).unlink(missing_ok=True)
    journal.unlink()
    sync_directory(journal.parent)


def _finish(journal, stage, record):
    if _identity(stage) is not None:
        _verify_stage(stage, record)
        shutil.rmtree(stage)
        sync_directory(stage.parent)
    _remove_journal(journal)


def publish_tree(stage, kind, entries, locks, check_stop, *, move=rename_and_sync):
    """Own staging and roll back all uncommitted changes on failure or restart."""
    journal = locks / f"tree-publication-{uuid4().hex}.json"
    try:
        with repository_lock(locks / "tree-publication.lock"):
            if next(locks.glob("tree-publication-*.json"), None) is not None:
                raise OSError("An earlier tree publication still requires recovery")
            destinations = dict(entries)
            for name, expected in entries:
                _check_destination(_paths(stage, kind, name)[1], expected, check_stop)
            record = {
                "stage": str(stage),
                "stage_identity": _identity(stage),
                "parent": _identity(stage.parent),
                "kind": kind,
                "done": False,
                "entries": [
                    (
                        name,
                        list(expected[Path(".")][0][:2]) if expected else None,
                        _identity(_paths(stage, kind, name)[0]),
                    )
                    for name, expected in entries
                ],
            }
            _verify_stage(stage, record)
            if any(staged is None for _, _, staged in record["entries"]):
                raise ValueError("Missing staged replacement")
            sync_directory(stage.parent)
            AtomicFile.write_bytes(journal, json.dumps(record).encode())
            try:
                for name, original, staged in record["entries"]:
                    check_stop()
                    _verify_stage(stage, record)
                    replacement, target, previous = _paths(stage, kind, name)
                    if _identity(target) != original or _identity(replacement) != staged:
                        raise ValueError(f"Tree publication entry changed: {target}")
                    expected = destinations[name]
                    _check_destination(target, expected, check_stop)
                    if original is not None:
                        move(target, previous, exclusive=True)
                        _check_destination(previous, expected, check_stop, moved=True)
                    move(replacement, target, exclusive=True)
                for name, original, _ in record["entries"]:
                    if original is not None:
                        previous = _paths(stage, kind, name)[2]
                        _check_destination(previous, destinations[name], check_stop, moved=True)
            except BaseException:
                _rollback(stage, record, move)
                record["done"] = True
                AtomicFile.write_bytes(journal, json.dumps(record).encode())
                _finish(journal, stage, record)
                raise
            record["done"] = True
            AtomicFile.write_bytes(journal, json.dumps(record).encode())
            try:
                _finish(journal, stage, record)
            except OSError:
                # The destination is committed. Maintenance can finish cleanup.
                return stage
    finally:
        if not journal.exists() and stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
    return None


def recover_tree_publications(locks):
    """Restore originals for abandoned transactions; retain ambiguous workspaces."""
    unresolved = []
    try:
        with repository_lock(locks / "tree-publication.lock", timeout=0):
            for journal in sorted(locks.glob("tree-publication-*.json")):
                try:
                    assert_no_link_components(journal)
                    record = json.loads(AtomicFile.read_bytes(journal))
                    stage = Path(record["stage"])
                    if record["done"] is not True:
                        _rollback(stage, record, rename_and_sync)
                        record["done"] = True
                        AtomicFile.write_bytes(journal, json.dumps(record).encode())
                    _finish(journal, stage, record)
                except (OSError, ValueError, KeyError, TypeError):
                    unresolved.append(str(journal))
    except FileLockBusyError:
        # A live publisher owns the journal. Keep managed directories this pass.
        return (str(locks / "tree-publication.lock"),)
    return tuple(unresolved)
