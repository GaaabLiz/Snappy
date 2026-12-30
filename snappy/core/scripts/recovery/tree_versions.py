"""Manage explicitly registered previous trees retained by script publication."""

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import sync_directory
from pylizlib.core.os.filesystem.tree import iter_tree_entry_stats_strict
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.core.scripts.recovery.tree_cleanup import remove_directory_tree
from snappy.core.scripts.recovery.tree_identity import (
    _identity,
    _paths,
    _valid_tree_identity,
    _verify_stage,
)
from snappy.core.scripts.storage.locking import repository_lock
from snappy.core.snap import SnapshotCatalogue
from snappy.core.snap.storage.coordination import catalogue_access
from snappy.core.snap.storage.retained_originals import RetainedOriginalRegistry

_REGISTRY_NAME = "tree-retained-versions.json"
_REGISTRY_VERSION = 1


@dataclass(frozen=True)
class RetainedTreeVersion:
    """One registered tree copy with its recorded size and recovery state."""

    id: str
    kind: str
    role: str
    destination: Path | None
    recovery_path: Path | None
    stage: Path | None
    created_at: str | None
    size_bytes: int | None
    status: str
    problem: str | None = None


class RetainedTreeSizeCancelled(Exception):
    """A user cancelled an on-demand scan of a retained tree's current size."""


def _registry_path(locks: Path) -> Path:
    return locks / _REGISTRY_NAME


def _is_windows() -> bool:
    """Return whether retained directory removal needs Windows reparse checks."""
    return os.name == "nt"


def _read_registry(locks: Path) -> list[object]:
    path = _registry_path(locks)
    assert_no_link_components(path)
    try:
        path.lstat()
    except FileNotFoundError:
        return []
    data = json.loads(AtomicFile.read_bytes(path))
    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data.get("version") != _REGISTRY_VERSION
        or not isinstance(data.get("versions"), list)
    ):
        raise ValueError(f"Invalid retained tree version registry: {path}")
    return data["versions"]


def _write_registry(locks: Path, records: list[object]) -> None:
    path = _registry_path(locks)
    assert_no_link_components(path)
    data = {"version": _REGISTRY_VERSION, "versions": records}
    AtomicFile.write_bytes(
        path, json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )


def _version_id(transaction_id: str, name: str, role: str = "previous") -> str:
    suffix = "" if role == "previous" else f"\0{role}"
    return hashlib.sha256(f"{transaction_id}\0{name}{suffix}".encode("utf-8")).hexdigest()


def _validate_record(record: object, *, allow_missing: bool = False):
    if not isinstance(record, dict):
        raise ValueError("Invalid retained tree version record")
    transaction_id = record.get("transaction_id")
    kind = record.get("kind")
    role = record.get("role", "previous")
    name = record.get("name")
    stage_value = record.get("stage")
    if (
        not isinstance(transaction_id, str)
        or not re.fullmatch(r"tree-publication-[0-9a-f]{32}", transaction_id)
        or kind not in {"copy", "zip"}
        or role not in {"previous", "rollback"}
        or not isinstance(name, str)
        or not name
        or Path(name).name != name
        or name in {".", ".."}
        or not isinstance(stage_value, str)
    ):
        raise ValueError("Invalid retained tree version identity")
    stage = Path(stage_value)
    stage_record = {
        "kind": kind,
        "parent": record.get("parent"),
        "stage_identity": record.get("stage_identity"),
    }
    if (
        not isinstance(record.get("id"), str)
        or record["id"] != _version_id(transaction_id, name, role)
        or not _valid_tree_identity(stage_record["parent"])
        or not _valid_tree_identity(stage_record["stage_identity"])
        or not stage.is_absolute()
        or ".." in stage.parts
    ):
        raise ValueError("Invalid retained tree version path record")
    _verify_stage(stage, stage_record)
    replacement, destination, previous = _paths(stage, kind, name)
    recovery = previous if role == "previous" else replacement
    if record.get("destination") != str(destination) or record.get("recovery_path") != str(
        recovery
    ):
        raise ValueError("Retained tree version paths do not match its publication")
    retained_identity = record.get("identity", record.get("original"))
    if not _valid_tree_identity(retained_identity):
        raise ValueError("Invalid retained tree identity")
    size_bytes = record.get("size_bytes")
    if size_bytes is not None and (type(size_bytes) is not int or size_bytes < 0):
        raise ValueError("Invalid retained tree size")
    current = _identity(recovery)
    if current is None and allow_missing:
        pass
    elif current != retained_identity:
        raise ValueError(f"Retained tree copy changed identity: {recovery}")
    created_at = record.get("created_at")
    if not isinstance(created_at, str):
        raise ValueError("Invalid retained tree version timestamp")
    timestamp = datetime.fromisoformat(created_at)
    if timestamp.utcoffset() is None:
        raise ValueError("Retained tree version timestamp must be timezone aware")
    return stage, destination, recovery, created_at


def _tree_size(path: Path, check_stop=lambda: None, on_entry=None) -> int:
    check_stop()
    info = path.lstat()
    if stat.S_ISREG(info.st_mode):
        if on_entry is not None:
            on_entry()
        check_stop()
        return info.st_size
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"Unsupported retained tree entry: {path}")
    size = 0

    def inspect(_entry, _metadata):
        check_stop()
        if on_entry is not None:
            on_entry()
        return True

    for entry, metadata in iter_tree_entry_stats_strict(path, entry_filter=inspect):
        if stat.S_ISREG(metadata.st_mode):
            size += metadata.st_size
        elif not stat.S_ISDIR(metadata.st_mode):
            raise ValueError(f"Unsupported retained tree entry: {entry}")
    check_stop()
    return size


def _view_record(record: object) -> RetainedTreeVersion:
    record_dict = record if isinstance(record, dict) else {}
    version_id = record_dict.get("id")
    identity = version_id if isinstance(version_id, str) else "unknown"
    kind_value = record_dict.get("kind")
    kind = kind_value if isinstance(kind_value, str) else "unknown"
    destination = (
        Path(record_dict["destination"])
        if isinstance(record_dict.get("destination"), str)
        else None
    )
    recovery = (
        Path(record_dict["recovery_path"])
        if isinstance(record_dict.get("recovery_path"), str)
        else None
    )
    stage = Path(record_dict["stage"]) if isinstance(record_dict.get("stage"), str) else None
    created_at = record_dict.get("created_at")
    if not isinstance(created_at, str):
        created_at = None
    try:
        _validate_record(record)
        if recovery is None:
            raise ValueError("Retained recovery path is unavailable")
        return RetainedTreeVersion(
            identity,
            kind,
            record_dict.get("role", "previous"),
            destination,
            recovery,
            stage,
            created_at,
            record_dict.get("size_bytes"),
            "valid",
        )
    except (OSError, TypeError, ValueError) as error:
        return RetainedTreeVersion(
            identity,
            kind,
            record_dict.get("role", "previous"),
            destination,
            recovery,
            stage,
            created_at,
            None,
            "damaged",
            str(error),
        )


def _locked_records(locks: Path) -> list[object]:
    with repository_lock(locks / "tree-publication.lock"):
        return _read_registry(locks)


def retained_tree_versions(locks: Path) -> tuple[RetainedTreeVersion, ...]:
    """List registered copies using persisted metadata without scanning their contents."""
    records = _locked_records(Path(locks))
    versions = [_view_record(record) for record in records]
    return tuple(
        sorted(versions, key=lambda version: (version.created_at or "", version.id), reverse=True)
    )


def retained_tree_version(locks: Path, version_id: str) -> RetainedTreeVersion:
    """Load one retained entry by its stable registry ID."""
    for record in _locked_records(Path(locks)):
        if isinstance(record, dict) and record.get("id") == version_id:
            return _view_record(record)
    raise KeyError(version_id)


def measure_retained_tree_version_size(
    locks: Path,
    version_id: str,
    *,
    is_cancelled=lambda: False,
    on_entry=None,
) -> int:
    """Measure one retained tree on demand, allowing the caller to cancel the scan.

    Args:
        locks (Path): Script profile lock and registry directory.
        version_id (str): Stable ID shown in the retained-version review UI.
        is_cancelled (Callable): Returns True when the user has cancelled the scan.
        on_entry (Callable | None): Called as each validated tree entry is visited.

    Returns:
        int: Current regular-file bytes below the retained path.

    Raises:
        KeyError: The registry does not contain the selected ID.
        RetainedTreeSizeCancelled: The caller requested cancellation.
        OSError: The retained tree cannot be read.
        ValueError: The retained tree is damaged or no longer has its registered identity.
    """
    records = _locked_records(Path(locks))
    record = next(
        (item for item in records if isinstance(item, dict) and item.get("id") == version_id),
        None,
    )
    if record is None:
        raise KeyError(version_id)
    _, _, recovery, _ = _validate_record(record)

    def check_stop():
        if is_cancelled():
            raise RetainedTreeSizeCancelled("Retained tree size scan cancelled")

    size = _tree_size(recovery, check_stop, on_entry)
    check_stop()
    if _identity(recovery) != record.get("identity", record.get("original")):
        raise ValueError(f"Retained tree copy changed identity while measuring: {recovery}")
    return size


def retained_tree_exclusion_entries(
    locks: Path,
) -> tuple[tuple[Path, int, int], ...]:
    """Return verified retained paths with the device and inode that identify each copy."""
    records = _locked_records(Path(locks))
    entries = []
    for record in records:
        if not isinstance(record, dict):
            continue
        try:
            stage, _, _, _ = _validate_record(record)
            identity = _identity(stage)
        except (OSError, TypeError, ValueError):
            continue
        if identity is None or identity != record.get("stage_identity"):
            continue
        entries.append((stage, identity[0], identity[1]))
    return tuple(dict.fromkeys(entries))


def retained_tree_exclusion_paths(locks: Path) -> tuple[Path, ...]:
    """Return verified retained paths that local backups may omit."""
    return tuple(path for path, _device, _inode in retained_tree_exclusion_entries(locks))


def register_retained_tree_versions(
    locks: Path, journal: Path, stage: Path, publication: dict, *, role: str = "previous"
) -> None:
    """Persist explicitly retained entries from a completed tree publication."""
    if role not in {"previous", "rollback"}:
        raise ValueError("Invalid retained tree copy role")
    retained_names = publication.get("rollback_retained") if role == "rollback" else None
    if retained_names is not None and (
        not isinstance(retained_names, list)
        or any(not isinstance(name, str) for name in retained_names)
        or len(set(retained_names)) != len(retained_names)
    ):
        raise ValueError("Invalid retained rollback entry list")
    retained_names = set(retained_names) if retained_names is not None else None
    records = _read_registry(locks)
    by_id = {record.get("id"): record for record in records if isinstance(record, dict)}
    created_at = publication.get("retained_at")
    if not isinstance(created_at, str):
        created_at = datetime.now(timezone.utc).isoformat()
    timestamp = datetime.fromisoformat(created_at)
    if timestamp.utcoffset() is None:
        raise ValueError("Retained tree version timestamp must be timezone aware")
    for name, original, staged in publication.get("entries", []):
        if retained_names is not None and name not in retained_names:
            continue
        retained_identity = original if role == "previous" else staged
        if retained_identity is None:
            continue
        replacement, destination, previous = _paths(stage, publication["kind"], name)
        recovery = previous if role == "previous" else replacement
        if _identity(recovery) != retained_identity:
            raise OSError(f"Retained tree copy changed identity before registration: {recovery}")
        sizes_key = "previous_sizes" if role == "previous" else "published_sizes"
        sizes = publication.get(sizes_key)
        size_bytes = sizes.get(name) if isinstance(sizes, dict) else None
        if size_bytes is not None and (type(size_bytes) is not int or size_bytes < 0):
            raise ValueError("Invalid retained tree size from publication")
        version_id = _version_id(journal.stem, name, role)
        record = {
            "id": version_id,
            "transaction_id": journal.stem,
            "kind": publication["kind"],
            "role": role,
            "name": name,
            "stage": str(stage),
            "stage_identity": publication["stage_identity"],
            "parent": publication["parent"],
            "identity": retained_identity,
            "destination": str(destination),
            "recovery_path": str(recovery),
            "created_at": created_at,
            "size_bytes": size_bytes,
        }
        existing = by_id.get(version_id)
        if existing is not None:
            normalized = dict(existing) if isinstance(existing, dict) else {}
            if "role" not in normalized:
                normalized["role"] = "previous"
            if "identity" not in normalized and "original" in normalized:
                normalized["identity"] = normalized["original"]
            normalized.pop("original", None)
            normalized.pop("size_bytes", None)
            comparable = dict(record)
            comparable.pop("size_bytes", None)
            if normalized != comparable:
                raise ValueError("Retained tree version ID conflicts with its registry record")
            if (
                isinstance(existing, dict)
                and "size_bytes" not in existing
                and size_bytes is not None
            ):
                existing["size_bytes"] = size_bytes
            continue
        records.append(record)
        by_id[version_id] = record
    _write_registry(locks, records)


def _remove_entry(path: Path, expected_identity: list[int]) -> None:
    assert_no_link_components(path)
    if _identity(path) != expected_identity:
        raise OSError(f"Retained original changed identity before deletion: {path}")
    info = path.lstat()
    if stat.S_ISDIR(info.st_mode):
        remove_directory_tree(path, windows=_is_windows())
    else:
        path.unlink()
    sync_directory(path.parent)


def _remove_empty_stage(stage: Path) -> None:
    for directory in (
        stage / "previous",
        stage / "extracted",
        stage / "replacement",
        stage,
    ):
        try:
            directory.rmdir()
        except FileNotFoundError:
            continue
        except OSError:
            break
        sync_directory(directory.parent)


def _registered_tree_identities(
    records: list[object],
    selected_id: str | None,
    fields: tuple[str, ...] = ("stage_identity", "identity", "original"),
) -> dict[tuple[int, int], set[str]]:
    registered: dict[tuple[int, int], set[str]] = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict) or (
            selected_id is not None and record.get("id") == selected_id
        ):
            continue
        record_id = record.get("id")
        label = (
            record_id
            if isinstance(record_id, str) and record_id
            else f"unidentified record {index + 1}"
        )
        for field in fields:
            identity = record.get(field)
            if (
                isinstance(identity, list)
                and _valid_tree_identity(identity)
                and type(identity[0]) is int
                and type(identity[1]) is int
            ):
                registered.setdefault((identity[0], identity[1]), set()).add(label)

    return registered


def registered_tree_stage_identities(locks: Path) -> frozenset[tuple[int, int]]:
    """Read stage identities even when a parent move made their paths stale."""
    return frozenset(_registered_tree_identities(_locked_records(locks), None, ("stage_identity",)))


def _nested_registered_versions(
    records: list[object], selected_id: str | None, recovery: Path
) -> tuple[str, ...]:
    """Find other registered retained resources physically inside a directory."""
    try:
        root = recovery.lstat()
    except FileNotFoundError:
        return ()
    if not stat.S_ISDIR(root.st_mode):
        return ()

    registered = _registered_tree_identities(records, selected_id)

    if not registered:
        return ()

    nested = set(registered.get((root.st_dev, root.st_ino), ()))
    for _entry, metadata in iter_tree_entry_stats_strict(recovery):
        nested.update(registered.get((metadata.st_dev, metadata.st_ino), ()))
    return tuple(sorted(nested))


def assert_no_nested_script_versions(locks: Path, roots, operation, *, publications=None):
    """Run a removal while script tree publication cannot change its recovery registry."""
    with repository_lock(locks / "tree-publication.lock"):
        records = _read_registry(locks)
        for root in roots:
            if _nested_registered_versions(records, None, root):
                raise ValueError(f"Folder contains a registered script recovery copy: {root}")
            if publications is not None and publications.has_retained_sources(root):
                raise ValueError(f"Folder contains a registered script text original: {root}")
        return operation()


def delete_catalogue_retained_original(
    catalogue: SnapshotCatalogue, record_id: str, *, locks: Path, publications=None
) -> None:
    """Keep independently registered script versions safe during catalogue deletion."""
    verify_root = (
        catalogue.remote_identity.verify if catalogue.remote_identity is not None else None
    )
    with catalogue_access(catalogue.path_catalogue, verify_root=verify_root):
        with repository_lock(locks / "tree-publication.lock"):
            records = _read_registry(locks)

            def validate_removal(path: Path) -> None:
                if publications is not None and publications.has_retained_sources(path):
                    raise ValueError("The retained original contains registered text originals.")
                nested = _nested_registered_versions(records, None, path)
                if nested:
                    raise ValueError(
                        "The retained original contains separately registered script versions: "
                        + ", ".join(nested)
                    )

            catalogue.delete_retained_original(record_id, validate_removal=validate_removal)


def delete_retained_tree_version(locks: Path, version_id: str, *, publications=None) -> None:
    """Delete one explicitly selected, identity-verified previous entry."""
    locks = Path(locks)
    with repository_lock(locks / "tree-publication.lock"):
        records = _read_registry(locks)
        record = next(
            (item for item in records if isinstance(item, dict) and item.get("id") == version_id),
            None,
        )
        if record is None:
            raise KeyError(version_id)
        stage, _, recovery, _ = _validate_record(record, allow_missing=True)
        if recovery.exists():
            if publications is not None and publications.has_retained_sources(recovery):
                raise ValueError("The retained tree contains registered text originals.")
            nested = _nested_registered_versions(records, version_id, recovery)
            library_registry = RetainedOriginalRegistry(locks)
            library_nested = library_registry.nested_record_ids(recovery)
            if nested or library_nested:
                raise ValueError(
                    "Cannot delete this retained tree because it contains separately "
                    f"registered retained versions: {', '.join((*nested, *library_nested))}"
                )
            expected = record.get("identity", record.get("original"))
            _remove_entry(recovery, expected)
        records.remove(record)
        _write_registry(locks, records)
        _remove_empty_stage(stage)


def remove_retained_tree_version_reference(locks: Path, version_id: str) -> None:
    """Remove a selected registry entry without changing any filesystem data.

    This is the safe way to dismiss a record whose retained path is missing,
    unavailable or has been replaced. The recorded files and publication stage
    are deliberately left in place for manual inspection.

    Args:
        locks (Path): Script profile lock and registry directory.
        version_id (str): Stable ID shown in the retained-version review UI.

    Returns:
        None: After only the selected ID's registry references are removed.

    Raises:
        KeyError: The registry does not contain the selected ID.
        OSError: Reading or atomically updating the registry fails.
        ValueError: The registry is malformed or redirected through a link.
    """
    locks = Path(locks)
    with repository_lock(locks / "tree-publication.lock"):
        records = _read_registry(locks)
        matching = [
            record
            for record in records
            if isinstance(record, dict) and record.get("id") == version_id
        ]
        if not matching:
            raise KeyError(version_id)
        _write_registry(
            locks,
            [
                record
                for record in records
                if not (isinstance(record, dict) and record.get("id") == version_id)
            ],
        )
