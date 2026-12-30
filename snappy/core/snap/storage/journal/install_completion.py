"""Publish a committed installation's narrow, idempotent shared update."""

import hashlib
import json
import os
import stat
from datetime import datetime
from pathlib import Path

from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.core.snap.storage.context import SnapshotStorage
from snappy.core.snap.storage.install_registry import (
    InstalledCopy,
    InstalledCopyRegistry,
    installed_root_identity,
)
from snappy.core.snap.storage.retained_originals import RetainedOriginalRegistry


def installation_revision(storage: SnapshotStorage) -> str:
    """Identify the captured generation independently of editable descriptions and installation
    dates.

    Args:
        storage (SnapshotStorage): Snapshot metadata whose captured generation is fingerprinted.

    Returns:
        str: SHA-256 digest of the snapshot identity, capture timestamps, and folder associations.
    """
    metadata = json.loads(storage.metadata.read_bytes(storage.path_snapshot_json))
    generation = {
        key: metadata.get(key)
        for key in ("id", "date_created", "capture_started_at", "capture_completed_at")
    }
    generation["directories"] = metadata.get("directories", [])
    return hashlib.sha256(
        json.dumps(generation, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def complete_local_install(
    storage: SnapshotStorage, data: dict, *, operation_id: str | None = None
) -> None:
    """Record the local installation and update only the shared last-used field.

    Args:
        storage (SnapshotStorage): Snapshot metadata and settings for the completed local
            installation.
        data (dict): Journal payload containing installed destinations, metadata revision, and
            last-used time.
        operation_id (str | None): Transaction workspace identity used when an older journal lacks
            an installation ID.

    Returns:
        None: Local installation records are written and matching shared metadata is updated.
    """
    records = [
        InstalledCopy(
            item["folder_id"],
            Path(item["path"]),
            root_identity=tuple(item["root_identity"]) if "root_identity" in item else None,
        )
        for item in data["installed_destinations"]
    ]
    InstalledCopyRegistry.for_catalogue(storage.path_catalogue, storage.settings).register(
        storage.snapshot.id, records, installation_id=data.get("installation_id", "")
    )
    RetainedOriginalRegistry.for_catalogue(
        storage.path_catalogue, storage.settings
    ).register_transaction(
        storage.snapshot.id,
        operation_id
        or data.get("installation_id")
        or f"legacy-{storage.snapshot.id}-{data.get('last_used', '')}",
        "install",
        data.get("entries", []),
    )
    if installation_revision(storage) != data["revision"]:
        return
    proposed = datetime.fromisoformat(data["last_used"])
    current = storage.metadata.from_json(storage.path_snapshot_json).date_last_used
    if current is None or proposed.timestamp() > current.timestamp():
        storage.metadata.update_field(
            storage.path_snapshot_json, "date_last_used", proposed.isoformat()
        )
        current = proposed
    storage.snapshot.date_last_used = current


def finalize_installed_root_modes(data: dict) -> None:
    """Apply the captured ordinary modes only after new merge roots are committed."""
    if os.name != "posix":
        return
    for entry in data.get("installed_destinations", ()):
        if "root_mode" not in entry:
            continue
        mode = entry["root_mode"]
        if type(mode) is not int or not 0 <= mode <= 0o777:
            raise ValueError("Invalid mode for a newly installed directory.")
        path = Path(entry["path"])
        assert_no_link_components(path)
        expected = tuple(entry["root_identity"])
        if installed_root_identity(path) != expected:
            raise ValueError(f"Installation destination changed: {path}")
        if stat.S_IMODE(path.lstat().st_mode) == mode:
            continue
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            metadata = os.fstat(fd)
            if (metadata.st_dev, metadata.st_ino) != expected[:2]:
                raise ValueError(f"Installation destination changed: {path}")
            os.fchmod(fd, mode)
        finally:
            os.close(fd)
