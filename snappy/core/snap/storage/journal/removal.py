"""Validate and recover the temporary moves made by associated-folder removal."""

import stat
from pathlib import Path
from typing import TypedDict

from pylizlib.core.log.pylizLogger import logger
from pylizlib.core.os.filesystem.durability import rename_and_sync
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.core.snap.storage.client_state import client_state_root, local_transaction_scope
from snappy.core.snap.storage.context import SnapshotStorage
from snappy.core.snap.storage.destinations import (
    validate_backup_separation,
    validate_destructive_destinations,
)
from snappy.core.snap.storage.install_registry import InstalledCopyRegistry
from snappy.core.snap.storage.journal.record import (
    SnapshotTransactionJournal,
    TransactionRecoveryError,
)
from snappy.core.snap.storage.layout import REMOVAL_RECOVERY_PREFIX, REMOVING_PREFIX
from snappy.core.snap.storage.retained_originals import RetainedOriginalRegistry


class _RemovalConflict(TypedDict):
    """Displaced directory retained when removal recovery finds a conflict."""

    destination: str
    backup: str
    had_original: bool


def removal_displacement(
    journal: SnapshotTransactionJournal, destination: Path, index: int
) -> Path:
    """Derive a short same-volume holding path owned by this journal.

    Args:
        journal (SnapshotTransactionJournal): Removal journal with a unique workspace name.
        destination (Path): Confirmed local directory to move.
        index (int): Entry index, unique even for siblings.

    Returns:
        Path: Generated sibling used to retain the original directory before commit.
    """
    retain = journal.payload["payload"].get("retain_displaced", False)
    prefix = REMOVAL_RECOVERY_PREFIX if retain else REMOVING_PREFIX
    return destination.with_name(f"{prefix}{journal.workspace.name}_{index}")


def recover_association_removal(
    journal: SnapshotTransactionJournal, storage: SnapshotStorage
) -> None:
    """Restore all displaced folders before commit, or finish cleaning them up after commit.

    Args:
        journal (SnapshotTransactionJournal): Persistent removal intent and commit decision.
        storage (SnapshotStorage): Snapshot state authorizing the recorded local paths.

    Returns:
        None: The journal is resolved, or remains for retry if cleanup fails.

    Raises:
        TransactionRecoveryError: A journal entry is invalid or a destination would be overwritten.
    """
    local = journal.payload["payload"].get("local_removal") is True
    scope = (
        local_transaction_scope(storage.path_catalogue, storage.settings, storage.snapshot.id)
        if local
        else storage.path_snapshot.resolve()
    )
    if journal.workspace.parent.parent != scope:
        raise TransactionRecoveryError("Removal journal is outside its snapshot scope.")
    associations = {
        item.folder_id: Path(item.original_path).absolute() for item in storage.snapshot.directories
    }
    retain = journal.payload["payload"].get("retain_displaced", False)
    if type(retain) is not bool:
        raise TransactionRecoveryError("Removal journal has an invalid recovery retention flag.")
    registered = journal.payload["payload"].get("registered_removal") is True
    entries = journal.payload["payload"].get("entries")
    if not isinstance(entries, list) or not entries:
        raise TransactionRecoveryError("Removal journal is missing its directory entries.")

    targets = []
    for entry in entries:
        folder_id = entry.get("folder_id") if isinstance(entry, dict) else None
        if local or registered:
            raw_path = entry.get("destination") if isinstance(entry, dict) else None
            if (
                not isinstance(folder_id, str)
                or not isinstance(raw_path, str)
                or not Path(raw_path).is_absolute()
            ):
                raise TransactionRecoveryError("Invalid local removal journal destination.")
            targets.append((folder_id, Path(raw_path)))
        else:
            if (
                not isinstance(folder_id, str)
                or folder_id not in associations
                or str(associations[folder_id]) != entry.get("destination")
            ):
                raise TransactionRecoveryError(
                    "Removal journal does not match the snapshot associations."
                )
            targets.append((folder_id, associations[folder_id]))

    registry = None
    if registered:
        registry = InstalledCopyRegistry.for_catalogue(storage.path_catalogue, storage.settings)
        registered_paths = registry.get(storage.snapshot.id)
        if registered_paths is None or (
            journal.payload["state"] not in {"commit_decided", "committed", "rollback_decided"}
            and not {path for _, path in targets} <= {record.path for record in registered_paths}
        ):
            raise TransactionRecoveryError(
                "Removal targets do not match the installation registry."
            )

    if local:
        validate_backup_separation(
            (path for _, path in targets),
            client_state_root(storage.path_catalogue, storage.settings),
        )

    destinations = validate_destructive_destinations(
        targets,
        catalogue_path=storage.path_catalogue,
        origin_os=None if local else storage.snapshot.os_created,
        backup_path=storage.settings.backup_path,
        operation="recover associated folder removal",
    )
    displaced = []
    for index, path in enumerate(destinations):
        holding_path = removal_displacement(journal, path, index)
        assert_no_link_components(holding_path)
        try:
            metadata = holding_path.lstat()
        except FileNotFoundError:
            continue
        identity = entries[index].get("identity")
        if not stat.S_ISDIR(metadata.st_mode) or (
            identity is not None and identity != [metadata.st_dev, metadata.st_ino]
        ):
            raise TransactionRecoveryError(
                f"Removal holding path '{holding_path}' has an unexpected identity."
            )
        displaced.append((path, holding_path))

    if journal.payload["state"] in {"commit_decided", "committed"}:
        if journal.payload["state"] == "commit_decided":
            journal.set_state("committed")
        InstalledCopyRegistry.for_catalogue(
            storage.path_catalogue, storage.settings
        ).invalidate_paths(set(destinations))
        if retain:
            RetainedOriginalRegistry.for_catalogue(
                storage.path_catalogue, storage.settings
            ).register_transaction(
                storage.snapshot.id,
                journal.workspace.name,
                "remove_associations",
                (
                    {"destination": str(path), "backup": str(holding_path), "had_original": True}
                    for path, holding_path in displaced
                ),
            )
            for path, holding_path in displaced:
                logger.warning(
                    "Retained removed directory '%s' for recovery at '%s'.", path, holding_path
                )
        cleanup_paths = () if retain else tuple(holding_path for _, holding_path in displaced)
        journal.finalize(cleanup_paths, "Associated folder removal")
        return

    conflicts: list[_RemovalConflict] = []
    for path, holding_path in reversed(displaced):
        try:
            rename_and_sync(holding_path, path, exclusive=True)
        except FileExistsError:
            conflicts.append(
                {"destination": str(path), "backup": str(holding_path), "had_original": True}
            )
    if conflicts:
        RetainedOriginalRegistry.for_catalogue(
            storage.path_catalogue, storage.settings
        ).register_transaction(
            storage.snapshot.id, journal.workspace.name, "remove_associations", conflicts
        )
        InstalledCopyRegistry.for_catalogue(
            storage.path_catalogue, storage.settings
        ).invalidate_paths({Path(item["destination"]) for item in conflicts})
        logger.warning("Kept conflicting removal originals in the recovery registry: %s", conflicts)
    journal.cleanup()
