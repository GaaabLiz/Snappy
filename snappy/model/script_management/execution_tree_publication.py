"""Recover interrupted local tree publications without replaying script actions."""

import hashlib
import json
import os
import shutil
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import rename_and_sync, sync_directory
from pylizlib.core.os.filesystem.locking import FileLockBusyError
from pylizlib.core.os.filesystem.tree import iter_tree_entry_stats_strict
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.model.script_management.execution_tree_cleanup import remove_directory_tree
from snappy.model.script_management.repository_lock import repository_lock

TREE_PUBLICATION_SCHEMA_VERSION = 1
TREE_PUBLICATION_PROGRESS_FILENAME = "publication-progress.jsonl"


@dataclass(frozen=True)
class TreePublicationEntry:
    """One destination and the staged paths retained for its recovery."""

    name: str
    destination: Path
    recovery_path: Path
    replacement_path: Path


@dataclass(frozen=True)
class TreePublicationRecovery:
    """A pending publication journal exposed to the recovery interface."""

    journal: Path
    stage: Path | None
    kind: str
    entries: tuple[TreePublicationEntry, ...]
    status: str = "valid"
    problem: str | None = None
    block_all: bool = False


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


def _descriptor_matches(path_info, descriptor_info):
    if os.name != "nt":
        return _version(path_info) == _version(descriptor_info)
    return (
        os.path.samestat(path_info, descriptor_info)
        and stat.S_IFMT(path_info.st_mode) == stat.S_IFMT(descriptor_info.st_mode)
        and path_info.st_size == descriptor_info.st_size
        and path_info.st_mtime_ns == descriptor_info.st_mtime_ns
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
                if not _descriptor_matches(info, os.fstat(stream.fileno())):
                    raise ValueError(f"Destination changed: {entry}")
                checksum = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    check_stop()
                    checksum.update(chunk)
                if not _descriptor_matches(info, os.fstat(stream.fileno())):
                    raise ValueError(f"Destination changed: {entry}")
                digest = checksum.digest()
        if _version(entry.lstat()) != _version(info):
            raise ValueError(f"Destination changed: {entry}")
        return _version(info), digest

    entries = {Path("."): capture(path, root)}
    if stat.S_ISDIR(root.st_mode):
        for entry, info in iter_tree_entry_stats_strict(path, entry_filter=inspect):
            entries[entry.relative_to(path)] = capture(entry, info)
        for relative, (version, _) in entries.items():
            if relative != Path(".") and stat.S_ISDIR(version[2]):
                if _version((path / relative).lstat()) != version:
                    raise ValueError(f"Destination changed: {path / relative}")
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


def _tree_content_fingerprint(path, check_stop):
    """Return a stable digest of entry names, types, permissions and file bytes."""
    return _tree_content_snapshot(path, check_stop)[0]


def _tree_content_snapshot(path, check_stop):
    """Capture a content digest and the total regular-file size in one walk."""
    contents = capture_destination(path, check_stop)
    if not contents:
        return None, 0
    digest = hashlib.sha256()
    size = 0
    for relative, (version, file_digest) in sorted(
        contents.items(), key=lambda item: item[0].as_posix()
    ):
        check_stop()
        name = os.fsencode(relative.as_posix())
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(version[0].to_bytes(16, "big"))
        digest.update(version[1].to_bytes(16, "big"))
        digest.update(stat.S_IFMT(version[2]).to_bytes(4, "big"))
        digest.update(stat.S_IMODE(version[2]).to_bytes(4, "big"))
        digest.update(version[3].to_bytes(8, "big"))
        digest.update(version[4].to_bytes(16, "big", signed=True))
        if relative != Path("."):
            digest.update(version[5].to_bytes(16, "big", signed=True))
        if file_digest is not None:
            digest.update(file_digest)
            size += version[3]
    return digest.hexdigest(), size


def _captured_tree_size(contents, check_stop):
    """Return regular-file bytes from a previously verified destination inventory."""
    size = 0
    for version, _ in contents.values():
        check_stop()
        if stat.S_ISREG(version[2]):
            size += version[3]
    return size


def _require_published_content(path, expected, check_stop=lambda: None):
    """Reject rollback when a published tree no longer matches its journal proof."""
    if not isinstance(expected, str) or not expected:
        raise OSError(f"Published content proof is unavailable; recovery files: {path}")
    if _tree_content_fingerprint(path, check_stop) != expected:
        raise OSError(f"Published content changed; recovery files: {path}")


def _paths(stage, kind, name):
    if not name or "/" in name or "\\" in name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid tree publication entry")
    if kind == "copy":
        return stage / "replacement", stage.parent / name, stage / "previous"
    if kind == "zip":
        return stage / "extracted" / name, stage.parent / name, stage / "previous" / name
    raise ValueError("Invalid tree publication kind")


def _valid_tree_identity(value):
    """Check the two persisted identity fields for a tree publication entry."""
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(type(part) is int for part in value)
        and value[0] >= 0
        and value[1] > 0
    )


def _publication_progress_path(stage, record):
    """Return the one allowed append-only progress file for a new journal."""
    if record.get("publication_progress") != TREE_PUBLICATION_PROGRESS_FILENAME:
        raise ValueError("Invalid tree publication progress path")
    path = Path(stage) / TREE_PUBLICATION_PROGRESS_FILENAME
    assert_no_link_components(path)
    return path


def _create_publication_progress(stage):
    """Create and durably publish an empty per-entry progress log."""
    stage = Path(stage)
    path = stage / TREE_PUBLICATION_PROGRESS_FILENAME
    assert_no_link_components(path)
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    descriptor = os.open(path, flags, 0o600)
    try:
        os.fsync(descriptor)
        info = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    sync_directory(stage)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Invalid tree publication progress file: {path}")
    identity = [info.st_dev, info.st_ino]
    if _identity(path) != identity:
        raise ValueError(f"Tree publication progress file changed: {path}")
    return identity


def _append_publication_progress(stage, record, name, *, known_names=None):
    """Durably record that one root entry may now be visible to another process."""
    if known_names is None:
        known_names = {item[0] for item in record["entries"]}
    if name not in known_names:
        raise ValueError("Unknown tree publication progress entry")
    path = _publication_progress_path(stage, record)
    expected = record.get("progress_identity")
    if not _valid_tree_identity(expected) or _identity(path) != expected:
        raise ValueError(f"Tree publication progress file changed: {path}")
    flags = os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        opened = os.fstat(descriptor)
        if [opened.st_dev, opened.st_ino] != expected or not stat.S_ISREG(opened.st_mode):
            raise ValueError(f"Tree publication progress file changed: {path}")
        event = (
            json.dumps({"name": name, "state": "publishing"}, separators=(",", ":")).encode()
            + b"\n"
        )
        remaining = memoryview(event)
        while remaining:
            written = os.write(descriptor, remaining)
            if written <= 0:
                raise OSError(f"Could not write tree publication progress: {path}")
            remaining = remaining[written:]
        os.fsync(descriptor)
        info = os.fstat(descriptor)
        if [info.st_dev, info.st_ino] != expected or _identity(path) != expected:
            raise ValueError(f"Tree publication progress file changed: {path}")
    finally:
        os.close(descriptor)


def _publication_states(stage, record):
    """Read legacy inline states or replay the append-only intent log.

    An incomplete final line is ignored because an append interrupted before
    its newline cannot authorize a rename. A complete malformed line is a
    damaged journal and remains available for manual recovery.
    """
    inline = record.get("publication_states")
    if isinstance(inline, dict):
        return inline
    if "publication_progress" not in record:
        return None

    names = [name for name, _, _ in record["entries"]]
    states = dict.fromkeys(names, "staged")
    path = _publication_progress_path(stage, record)
    expected = record.get("progress_identity")
    if not _valid_tree_identity(expected):
        raise ValueError("Invalid tree publication progress identity")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        opened = os.fstat(descriptor)
        if [opened.st_dev, opened.st_ino] != expected or not stat.S_ISREG(opened.st_mode):
            raise ValueError(f"Tree publication progress file changed: {path}")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            while line := stream.readline(1024 * 1024 + 1):
                if len(line) > 1024 * 1024:
                    raise ValueError("Tree publication progress entry is too large")
                if not line.endswith(b"\n"):
                    # The writer fsyncs complete lines before any corresponding
                    # rename. A torn final append therefore cannot authorize a
                    # publication and is safe to ignore.
                    break
                try:
                    event = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    raise ValueError("Invalid tree publication progress entry") from error
                if (
                    not isinstance(event, dict)
                    or set(event) != {"name", "state"}
                    or not isinstance(event["name"], str)
                    or event["name"] not in states
                    or event["state"] != "publishing"
                    or states[event["name"]] != "staged"
                ):
                    raise ValueError("Invalid tree publication progress transition")
                states[event["name"]] = "publishing"
        info = os.fstat(descriptor)
        if [info.st_dev, info.st_ino] != expected or _identity(path) != expected:
            raise ValueError(f"Tree publication progress file changed: {path}")
    finally:
        os.close(descriptor)
    return states


def _remove_publication_progress(stage, record):
    """Remove a finished journal's progress log after its recovery decision is durable."""
    if "publication_progress" not in record:
        return
    path = _publication_progress_path(stage, record)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    expected = record.get("progress_identity")
    if (
        not _valid_tree_identity(expected)
        or [info.st_dev, info.st_ino] != expected
        or not stat.S_ISREG(info.st_mode)
    ):
        raise ValueError(f"Tree publication progress file changed: {path}")
    path.unlink()
    sync_directory(Path(stage))


def _validate_publication_metadata(record, names):
    """Validate fields shared by publication and recovery before path checks."""
    version = record.get("version", TREE_PUBLICATION_SCHEMA_VERSION)
    if type(version) is not int or version != TREE_PUBLICATION_SCHEMA_VERSION:
        raise ValueError("Unsupported tree publication journal version")
    if not _valid_tree_identity(record.get("parent")):
        raise ValueError("Invalid tree publication parent identity")
    if not _valid_tree_identity(record.get("stage_identity")):
        raise ValueError("Invalid tree publication workspace identity")

    if "retain_previous" in record and type(record["retain_previous"]) is not bool:
        raise ValueError("Invalid retained-previous decision")
    if "published_content" in record:
        fingerprints = record["published_content"]
        if not isinstance(fingerprints, dict) or set(fingerprints) != set(names):
            raise ValueError("Invalid published-content fingerprint map")
        if any(
            not isinstance(value, str)
            or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)
            for value in fingerprints.values()
        ):
            raise ValueError("Invalid published-content fingerprint")
    if "publication_states" in record:
        if "publication_progress" in record or "progress_identity" in record:
            raise ValueError("Mixed tree publication progress formats")
        states = record["publication_states"]
        if not isinstance(states, dict) or set(states) != set(names):
            raise ValueError("Invalid tree publication progress map")
        if any(value not in {"staged", "publishing", "published"} for value in states.values()):
            raise ValueError("Invalid tree publication progress state")
    elif "publication_progress" in record:
        if record[
            "publication_progress"
        ] != TREE_PUBLICATION_PROGRESS_FILENAME or not _valid_tree_identity(
            record.get("progress_identity")
        ):
            raise ValueError("Invalid tree publication progress log")
    elif "progress_identity" in record:
        raise ValueError("Tree publication progress identity has no log")
    if "outcome" in record and record["outcome"] not in {"rollback", "published"}:
        raise ValueError("Invalid completed tree publication outcome")
    if "rollback_retained" in record:
        retained = record["rollback_retained"]
        if (
            not isinstance(retained, list)
            or any(not isinstance(name, str) or name not in names for name in retained)
            or len(set(retained)) != len(retained)
        ):
            raise ValueError("Invalid retained rollback entry list")
    if "retained_at" in record and not isinstance(record["retained_at"], str):
        raise ValueError("Invalid retained-tree timestamp")
    if "registration_error" in record and (
        not isinstance(record["registration_error"], str) or not record["registration_error"]
    ):
        raise ValueError("Invalid retained-tree registration error")


def _validate_tree_publication_record(record):
    """Validate a complete recovery journal before any filesystem mutation."""
    if not isinstance(record, dict) or type(record.get("done")) is not bool:
        raise ValueError("Invalid tree publication decision")
    stage_value = record.get("stage")
    kind = record.get("kind")
    raw_entries = record.get("entries")
    if (
        not isinstance(stage_value, str)
        or kind not in {"copy", "zip"}
        or not isinstance(raw_entries, list)
    ):
        raise ValueError("Invalid tree publication journal")
    stage = Path(stage_value)
    if (
        not stage.is_absolute()
        or ".." in stage.parts
        or not stage.name.startswith(f".snappy-{kind}-")
    ):
        raise ValueError("Invalid tree publication workspace path")

    entries = []
    for item in raw_entries:
        if not isinstance(item, list) or len(item) != 3:
            raise ValueError("Invalid tree publication entry")
        name, original, staged = item
        if not isinstance(name, str):
            raise ValueError("Invalid tree publication entry name")
        _paths(stage, kind, name)
        if original is not None and not _valid_tree_identity(original):
            raise ValueError("Invalid original tree identity")
        if not _valid_tree_identity(staged):
            raise ValueError("Invalid staged tree identity")
        entries.append((name, original, staged))
    names = [name for name, _, _ in entries]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate tree publication entry")
    _validate_publication_metadata(record, names)
    return stage, kind, tuple(entries)


def _stage_scope_is_identifiable(stage, record):
    """Check whether a journal still identifies its original destination parent."""
    try:
        return (
            stage.is_absolute()
            and ".." not in stage.parts
            and stage.name.startswith(f".snappy-{record['kind']}-")
            and _identity(stage.parent) == record["parent"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _publication_conflict(stage, record):
    """Return a reason when entry identities do not match any safe recovery state."""
    published_content = record.get("published_content")
    if not isinstance(published_content, dict):
        published_content = {}
    for name, original, staged in record["entries"]:
        replacement, destination, recovery = _paths(stage, record["kind"], name)
        current, saved, pending = map(_identity, (destination, recovery, replacement))
        if original is None:
            safe = (current is None and saved is None and pending == staged) or (
                current == staged and saved is None and pending is None
            )
        else:
            safe = (
                (current == original and saved is None and pending == staged)
                or (current is None and saved == original and pending == staged)
                or (current == staged and saved == original and pending is None)
            )
        if not safe:
            return f"Publication entries conflict at {destination}"
        if pending == staged:
            try:
                _require_published_content(replacement, published_content.get(name))
            except (OSError, ValueError) as error:
                return str(error)
        elif current == staged:
            try:
                _require_published_content(destination, published_content.get(name))
            except (OSError, ValueError) as error:
                return str(error)
    return None


def _rollback_retained_names(stage, record):
    """Return only replacements whose publication intent reached the journal."""
    states = _publication_states(stage, record)
    if not isinstance(states, dict):
        # Older journals lack progress information. Preserve their entire stage.
        return [name for name, _, _ in record["entries"]]
    return [
        name for name, _, _ in record["entries"] if states.get(name) in {"publishing", "published"}
    ]


def _remove_unretained_rollback_entries(stage, record, retained_names):
    """Discard staged roots that were never exposed to the destination."""
    retained = set(retained_names)
    for name, _, staged in record["entries"]:
        if name in retained:
            continue
        replacement = _paths(stage, record["kind"], name)[0]
        current = _identity(replacement)
        if current is None:
            continue
        if current != staged:
            raise OSError(
                f"Unpublished replacement changed identity; recovery files: {replacement}"
            )
        info = replacement.lstat()
        if stat.S_ISDIR(info.st_mode):
            remove_directory_tree(replacement, windows=os.name == "nt")
        elif stat.S_ISREG(info.st_mode):
            replacement.unlink()
        else:
            raise OSError(f"Unsupported unpublished replacement: {replacement}")
        sync_directory(replacement.parent)


def _infer_completed_outcome(stage, record):
    """Infer the decision of an older completed journal from its filesystem state."""
    rollback = True
    published = True
    for name, original, staged in record["entries"]:
        replacement, destination, recovery = _paths(stage, record["kind"], name)
        current, saved, pending = map(_identity, (destination, recovery, replacement))
        rollback = rollback and current == original and saved is None and pending == staged
        published = published and current == staged and pending is None and saved == original
    if rollback:
        return "rollback"
    if published:
        return "published"
    raise ValueError(f"Cannot determine completed tree publication outcome: {stage}")


def _damaged_publication(
    journal, problem, *, stage=None, kind="unknown", entries=(), block_all=True
):
    """Build an inspectable journal record when its recovery data is incomplete."""
    return TreePublicationRecovery(
        journal,
        stage,
        kind,
        tuple(entries),
        status="damaged",
        problem=str(problem),
        block_all=block_all,
    )


def _pending_tree_publications(locks):
    pending = []
    for journal in sorted(locks.glob("tree-publication-*.json")):
        try:
            assert_no_link_components(journal)
            record = json.loads(AtomicFile.read_bytes(journal))
            if not isinstance(record, dict):
                raise ValueError("Journal root is not an object")
        except (OSError, ValueError, TypeError) as error:
            pending.append(_damaged_publication(journal, error))
            continue
        done = record.get("done")
        if type(done) is not bool:
            pending.append(_damaged_publication(journal, "Invalid tree publication decision"))
            continue
        try:
            stage_value = record["stage"]
            if not isinstance(stage_value, str):
                raise ValueError("Invalid tree publication workspace path")
            stage = Path(stage_value)
            kind = record["kind"]
            raw_entries = record["entries"]
            if kind not in {"copy", "zip"} or not isinstance(raw_entries, list):
                raise ValueError("Invalid tree publication journal")
            entries = []
            validated_entries = []
            for item in raw_entries:
                if not isinstance(item, list) or len(item) != 3:
                    raise ValueError("Invalid tree publication entry")
                name, original, staged = item
                if not isinstance(name, str):
                    raise ValueError("Invalid tree publication entry name")
                replacement, destination, recovery = _paths(stage, kind, name)
                if original is not None and not _valid_tree_identity(original):
                    raise ValueError("Invalid original tree identity")
                if not _valid_tree_identity(staged):
                    raise ValueError("Invalid staged tree identity")
                entries.append(TreePublicationEntry(name, destination, recovery, replacement))
                validated_entries.append((name, original, staged))
            names = [name for name, _, _ in validated_entries]
            if len(set(names)) != len(names):
                raise ValueError("Duplicate tree publication entry")
        except (KeyError, OSError, TypeError, ValueError) as error:
            pending.append(_damaged_publication(journal, error, block_all=True))
            continue

        try:
            _validate_publication_metadata(record, names)
            _verify_stage(stage, record)
            if not done or (
                record.get("outcome") == "rollback" and "rollback_retained" not in record
            ):
                _publication_states(stage, {**record, "entries": validated_entries})
        except (KeyError, OSError, TypeError, ValueError) as error:
            pending.append(
                _damaged_publication(
                    journal,
                    error,
                    stage=stage,
                    kind=kind,
                    entries=entries,
                    block_all=not _stage_scope_is_identifiable(stage, record),
                )
            )
            continue
        if done:
            try:
                outcome = record.get("outcome") or _infer_completed_outcome(stage, record)
                if outcome not in {"rollback", "published"}:
                    raise ValueError("Invalid completed tree publication outcome")
            except (OSError, KeyError, TypeError, ValueError) as error:
                pending.append(
                    _damaged_publication(
                        journal,
                        error,
                        stage=stage,
                        kind=kind,
                        entries=entries,
                        block_all=not _stage_scope_is_identifiable(stage, record),
                    )
                )
                continue
            pending.append(
                TreePublicationRecovery(
                    journal,
                    stage,
                    kind,
                    tuple(entries),
                    status=(
                        "registration_pending"
                        if record.get("registration_error")
                        else "cleanup_pending"
                    ),
                    problem=record.get("registration_error")
                    or "The completed publication still has recovery data to register or clean up.",
                )
            )
            continue
        try:
            conflict = _publication_conflict(stage, {**record, "entries": validated_entries})
        except (OSError, ValueError, TypeError) as error:
            conflict = str(error)
        pending.append(
            TreePublicationRecovery(
                journal,
                stage,
                kind,
                tuple(entries),
                status="conflict" if conflict else "valid",
                problem=conflict,
            )
        )
    return tuple(pending)


def pending_tree_publications(locks):
    """Return pending journals for review, serialized with active publishers."""
    with repository_lock(locks / "tree-publication.lock", timeout=0):
        return _pending_tree_publications(locks)


def tree_publication_affects_path(publication, path):
    """Return whether a pending publication may read, replace or recover a path."""
    if publication.block_all:
        return True
    scopes = [publication.stage] if publication.stage is not None else []
    for entry in publication.entries:
        scopes.extend((entry.destination, entry.recovery_path, entry.replacement_path))
    return any(_paths_overlap(path, scope) for scope in scopes)


def _paths_overlap(first, second):
    first = os.path.normpath(os.path.abspath(first)).casefold()
    second = os.path.normpath(os.path.abspath(second)).casefold()
    try:
        common = os.path.commonpath((first, second))
    except ValueError:
        return False
    return common == first or common == second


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
    published_content = record.get("published_content")
    if not isinstance(published_content, dict):
        published_content = {}
    for name, original, staged in reversed(record["entries"]):
        try:
            replacement, target, previous = _paths(stage, record["kind"], name)
            current, saved, pending = map(_identity, (target, previous, replacement))
            if current == staged and pending is None and saved == original:
                _require_published_content(target, published_content.get(name))
                move(target, replacement, exclusive=True)
                _require_published_content(replacement, published_content.get(name))
                current, pending = None, staged
            if current is None and original is not None and saved == original and pending == staged:
                _require_published_content(replacement, published_content.get(name))
                move(previous, target, exclusive=True)
                current, saved = original, None
            if current != original or saved is not None or pending != staged:
                raise OSError(f"Cannot safely restore {target}; recovery files: {stage}")
        except (OSError, ValueError) as error:
            conflicts.append(error)
    if not conflicts:
        for name, _, staged in record["entries"]:
            try:
                replacement = _paths(stage, record["kind"], name)[0]
                if _identity(replacement) == staged:
                    _require_published_content(replacement, published_content.get(name))
            except (OSError, ValueError) as error:
                conflicts.append(error)
    if conflicts:
        raise OSError(f"Could not finish rollback; recovery files: {stage}") from conflicts[0]
    record["rollback_retained"] = _rollback_retained_names(stage, record)


def _remove_journal(journal):
    AtomicFile.previous_path(journal).unlink(missing_ok=True)
    journal.unlink()
    sync_directory(journal.parent)


def _register_retained_versions(journal, stage, record, *, role="previous"):
    """Record retained trees and persist any failure for the recovery UI."""
    from snappy.model.script_management.execution_tree_versions import (
        register_retained_tree_versions,
    )

    try:
        register_retained_tree_versions(journal.parent, journal, stage, record, role=role)
    except Exception as error:
        record["registration_error"] = f"{type(error).__name__}: {error}"
        try:
            AtomicFile.write_bytes(journal, json.dumps(record).encode())
        except Exception as persist_error:
            error.add_note(f"Could not persist retained-tree registration error: {persist_error}")
        raise OSError(f"Could not register retained tree versions: {error}") from error
    if record.pop("registration_error", None) is not None:
        AtomicFile.write_bytes(journal, json.dumps(record).encode())


def _finish(journal, stage, record):
    retained = False
    if _identity(stage) is not None:
        _verify_stage(stage, record)
        _remove_publication_progress(stage, record)
        outcome = record.get("outcome")
        rollback_names = record.get("rollback_retained", [])
        if outcome == "rollback":
            if not isinstance(rollback_names, list) or not set(rollback_names).issubset(
                {name for name, _, _ in record["entries"]}
            ):
                raise ValueError("Invalid retained rollback entry list")
            _remove_unretained_rollback_entries(stage, record, rollback_names)
        if outcome == "rollback" and rollback_names:
            for name, _, staged in record["entries"]:
                if (
                    name in rollback_names
                    and _identity(_paths(stage, record["kind"], name)[0]) != staged
                ):
                    raise OSError(
                        f"Rolled-back replacement changed identity; recovery files: {stage}"
                    )
            retained_at = record.get("retained_at")
            if not isinstance(retained_at, str):
                record["retained_at"] = datetime.now(timezone.utc).isoformat()
                AtomicFile.write_bytes(journal, json.dumps(record).encode())
            _register_retained_versions(journal, stage, record, role="rollback")
            retained = True
            try:
                (stage / "previous").rmdir()
            except OSError:
                pass
        else:
            retained = record.get("retain_previous") is True and any(
                original is not None
                and _identity(_paths(stage, record["kind"], name)[2]) is not None
                for name, original, _ in record["entries"]
            )
        if retained and not (outcome == "rollback" and rollback_names):
            retained_at = record.get("retained_at")
            if not isinstance(retained_at, str):
                record["retained_at"] = datetime.now(timezone.utc).isoformat()
                AtomicFile.write_bytes(journal, json.dumps(record).encode())
            _register_retained_versions(journal, stage, record)
            extracted = stage / "extracted"
            if extracted.is_dir():
                try:
                    extracted.rmdir()
                except OSError:
                    pass
        elif not retained:
            shutil.rmtree(stage)
            sync_directory(stage.parent)
    elif record.get("outcome") == "rollback" and record.get("rollback_retained"):
        raise OSError(f"Retained rollback workspace is missing: {stage}")
    _remove_journal(journal)
    return retained


def _durable_file_identity(info):
    return (info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode), info.st_size, info.st_mtime_ns)


def _staged_mode_matches(observed, expected):
    if os.name == "nt":
        return bool(observed & stat.S_IWUSR) == bool(expected & stat.S_IWUSR)
    return observed == expected


def _sync_staged_file(path, expected, check_stop=lambda: None):
    """Flush one staged file and its final metadata before publication."""
    expected_mode = stat.S_IMODE(expected.st_mode)
    writable_mode = expected_mode | stat.S_IWUSR
    temporarily_writable = writable_mode != expected_mode
    if temporarily_writable:
        assert_no_link_components(path)
        os.chmod(path, writable_mode)

    try:
        check_stop()
        opened_info = path.lstat()
        if _durable_file_identity(opened_info) != _durable_file_identity(
            expected
        ) or not _staged_mode_matches(stat.S_IMODE(opened_info.st_mode), writable_mode):
            raise ValueError(f"Staged file changed while preparing publication: {path}")
        descriptor = AtomicFile.open_file(
            path,
            os.O_WRONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0),
        )
        try:
            if not _descriptor_matches(opened_info, os.fstat(descriptor)):
                raise ValueError(f"Staged file changed while opening it for sync: {path}")
            check_stop()
            os.fsync(descriptor)
            check_stop()
            if not _descriptor_matches(opened_info, os.fstat(descriptor)):
                raise ValueError(f"Staged file changed while syncing it: {path}")
            if temporarily_writable:
                os.chmod(path, expected_mode)
                restored_info = path.lstat()
                if _durable_file_identity(restored_info) != _durable_file_identity(
                    expected
                ) or not _staged_mode_matches(stat.S_IMODE(restored_info.st_mode), expected_mode):
                    raise ValueError(f"Staged file changed while restoring its mode: {path}")
                check_stop()
                os.fsync(descriptor)
                check_stop()
                if not _descriptor_matches(restored_info, os.fstat(descriptor)):
                    raise ValueError(f"Staged file changed while syncing its mode: {path}")
        finally:
            os.close(descriptor)
    finally:
        if temporarily_writable:
            try:
                current = path.lstat()
            except FileNotFoundError:
                pass
            else:
                if stat.S_IMODE(current.st_mode) != expected_mode:
                    os.chmod(path, expected_mode)


def _sync_staged_tree(stage, check_stop=lambda: None):
    """Flush staged file contents and directory entries from leaves upward."""
    stage = Path(stage)
    assert_no_link_components(stage)
    files = []
    directories = []

    def collect(path, info):
        check_stop()
        if stat.S_ISDIR(info.st_mode):
            directories.append((path, info))
        elif stat.S_ISREG(info.st_mode):
            files.append((path, info))
        else:
            raise ValueError(f"Unsupported staged entry: {path}")
        return True

    # The strict walker invokes the filter for the root as well as descendants.
    for _ in iter_tree_entry_stats_strict(stage, entry_filter=collect):
        pass
    for path, info in files:
        check_stop()
        _sync_staged_file(path, info, check_stop)
    for path, expected in sorted(directories, key=lambda item: len(item[0].parts), reverse=True):
        check_stop()
        assert_no_link_components(path)
        if _version(path.lstat()) != _version(expected):
            raise ValueError(f"Staged directory changed while preparing publication: {path}")
        sync_directory(path)
        check_stop()
        if _version(path.lstat()) != _version(expected):
            raise ValueError(f"Staged directory changed while syncing it: {path}")


def publish_tree(stage, kind, entries, locks, check_stop, *, move=rename_and_sync):
    """Own staging and roll back all uncommitted changes on failure or restart."""
    journal = locks / f"tree-publication-{uuid4().hex}.json"
    preserve_stage = False
    try:
        with repository_lock(locks / "tree-publication.lock"):
            destinations = dict(entries)
            pending = _pending_tree_publications(locks)
            if any(publication.block_all for publication in pending):
                raise OSError(
                    "An earlier tree publication cannot be scoped safely; recovery is required"
                )
            for name, _ in entries:
                target = _paths(stage, kind, name)[1]
                if any(
                    _paths_overlap(target, entry.destination)
                    for publication in pending
                    for entry in publication.entries
                ):
                    raise OSError(
                        f"An earlier tree publication still requires recovery for: {target}"
                    )
            for name, expected in entries:
                _check_destination(_paths(stage, kind, name)[1], expected, check_stop)
            record = {
                "version": TREE_PUBLICATION_SCHEMA_VERSION,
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
                "previous_sizes": {
                    name: _captured_tree_size(expected, check_stop) if expected else None
                    for name, expected in entries
                },
            }
            record["retain_previous"] = any(
                original is not None for _, original, _ in record["entries"]
            )
            _verify_stage(stage, record)
            if any(staged is None for _, _, staged in record["entries"]):
                raise ValueError("Missing staged replacement")
            _sync_staged_tree(stage, check_stop)
            check_stop()
            sync_directory(stage.parent)
            check_stop()
            published_content = {}
            published_sizes = {}
            for name, _ in entries:
                published_content[name], published_sizes[name] = _tree_content_snapshot(
                    _paths(stage, kind, name)[0], check_stop
                )
            record["published_content"] = published_content
            record["published_sizes"] = published_sizes
            record["publication_progress"] = TREE_PUBLICATION_PROGRESS_FILENAME
            record["progress_identity"] = _create_publication_progress(stage)
            AtomicFile.write_bytes(journal, json.dumps(record).encode())
            publication_names = {name for name, _, _ in record["entries"]}
            try:
                for name, original, staged in record["entries"]:
                    check_stop()
                    _verify_stage(stage, record)
                    replacement, target, previous = _paths(stage, kind, name)
                    if _identity(target) != original or _identity(replacement) != staged:
                        raise ValueError(f"Tree publication entry changed: {target}")
                    expected = destinations[name]
                    _check_destination(target, expected, check_stop)
                    _append_publication_progress(stage, record, name, known_names=publication_names)
                    if original is not None:
                        move(target, previous, exclusive=True)
                        _check_destination(previous, expected, check_stop, moved=True)
                    move(replacement, target, exclusive=True)
                for name, original, _ in record["entries"]:
                    target = _paths(stage, kind, name)[1]
                    _require_published_content(target, published_content.get(name), check_stop)
                    if original is not None:
                        previous = _paths(stage, kind, name)[2]
                        _check_destination(previous, destinations[name], check_stop, moved=True)
            except BaseException:
                _rollback(stage, record, move)
                record["outcome"] = "rollback"
                record["done"] = True
                AtomicFile.write_bytes(journal, json.dumps(record).encode())
                preserve_stage = bool(record.get("rollback_retained"))
                _finish(journal, stage, record)
                raise
            if record["retain_previous"]:
                record["retained_at"] = datetime.now(timezone.utc).isoformat()
            record["outcome"] = "published"
            record["done"] = True
            AtomicFile.write_bytes(journal, json.dumps(record).encode())
            preserve_stage = record["retain_previous"]
            try:
                retained = _finish(journal, stage, record)
            except (OSError, ValueError):
                # The destination is committed. Maintenance can finish cleanup.
                return stage
            return stage if retained else None
    finally:
        if not journal.exists() and stage.exists() and not preserve_stage:
            shutil.rmtree(stage, ignore_errors=True)
    return None


def _recover_tree_publication(journal):
    assert_no_link_components(journal)
    record = json.loads(AtomicFile.read_bytes(journal))
    stage, _, _ = _validate_tree_publication_record(record)
    if record["done"] is False:
        _rollback(stage, record, rename_and_sync)
        record["outcome"] = "rollback"
        record["done"] = True
        AtomicFile.write_bytes(journal, json.dumps(record).encode())
    elif record.get("outcome") is None:
        record["outcome"] = _infer_completed_outcome(stage, record)
        if record["outcome"] == "rollback":
            record["rollback_retained"] = _rollback_retained_names(stage, record)
        AtomicFile.write_bytes(journal, json.dumps(record).encode())
    elif record.get("outcome") == "rollback" and "rollback_retained" not in record:
        record["rollback_retained"] = _rollback_retained_names(stage, record)
        AtomicFile.write_bytes(journal, json.dumps(record).encode())
    _finish(journal, stage, record)


def recover_tree_publication(locks, journal):
    """Retry one selected tree-publication journal and leave other journals alone."""
    locks = Path(locks).absolute()
    journal = Path(journal).absolute()
    if (
        journal.parent != locks
        or not journal.name.startswith("tree-publication-")
        or journal.suffix != ".json"
    ):
        raise ValueError("Invalid tree publication journal path")
    lock = locks / "tree-publication.lock"
    try:
        with repository_lock(lock, timeout=0):
            try:
                journal.lstat()
            except FileNotFoundError:
                return ()
            try:
                _recover_tree_publication(journal)
            except (OSError, ValueError, KeyError, TypeError):
                return (str(journal),)
    except FileLockBusyError:
        return (str(lock),)
    return ()


def recover_tree_publications(locks):
    """Retry all abandoned tree publications; retain ambiguous workspaces."""
    unresolved = []
    try:
        with repository_lock(locks / "tree-publication.lock", timeout=0):
            for journal in sorted(locks.glob("tree-publication-*.json")):
                try:
                    _recover_tree_publication(journal)
                except (OSError, ValueError, KeyError, TypeError):
                    unresolved.append(str(journal))
    except FileLockBusyError:
        # A live publisher owns the journal. Keep managed directories this pass.
        return (str(locks / "tree-publication.lock"),)
    return tuple(unresolved)
