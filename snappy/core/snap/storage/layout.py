"""Persistent names reserved by the snapshot engine."""

from collections.abc import Iterable
from pathlib import Path

from pylizlib.core.os.filesystem.entries import entry_exists

BACKUP_MANIFEST_FORMAT = "snappy-snapshot-backup"
BACKUP_MANIFEST_NAME = ".snappy_backup_manifest.json"
CATALOGUE_ID_FILENAME = ".snappy_catalogue_id"
CATALOGUE_LOCK_FILENAME = ".snappy_snapshot.lock"
CATALOGUE_RANGE_LOCK_FILENAME = ".snappy_catalogue.lock"
CLIENT_ID_FILENAME = ".snappy_client_id"
CLIENT_PATHS_DIRECTORY = ".snappy_client_paths"
DELETE_PREFIX = ".snappy-delete-"
INSTALL_REGISTRY_FILENAME = ".snappy_installed_copies.json"
INSTALL_REGISTRY_FORMAT = "snappy-installed-copies"
RECOVERY_OWNER_NAMESPACE = "snappy-recovery"
REMOVAL_RECOVERY_PREFIX = ".snappy-removal-recovery-"
REMOVING_PREFIX = ".snappy_removing_"
RETAINED_ORIGINALS_FILENAME = ".snappy_retained_originals.json"
RETAINED_ORIGINALS_FORMAT = "snappy-retained-originals"
SHARED_RETAINED_ORIGINALS_FILENAME = ".snappy_retained_originals_shared.json"
TRANSACTION_DIRECTORY = ".snappy_transactions"
USER_STATE_DIRECTORY = ".snappy"


# Recognize incompatible roots only to prevent writes under a different locking protocol.
_UNSUPPORTED_ROOT_MARKERS = (
    ".pyliz_client_paths",
    ".pyliz_catalogue_id",
    ".pyliz_snapshot.lock",
    ".pyliz_catalogue.lock",
    ".pyliz_transactions",
    ".pyliz_client_id",
    ".pyliz_installed_copies.json",
    ".pyliz_retained_originals.json",
)


def require_supported_root(root: Path) -> None:
    """Refuse an earlier catalogue or private state directory before writing.

    Args:
        root (Path): Directory selected for catalogue coordination.

    Raises:
        ValueError: A marker from the incompatible layout is present.
    """
    if any(entry_exists(root / name) for name in _UNSUPPORTED_ROOT_MARKERS):
        raise ValueError(f"Unsupported Pyliz snapshot layout at '{root}'. Choose a new directory.")


def reject_previous_archive(names: Iterable[str]) -> None:
    """Reject previous-format or mixed backup manifests at the archive root."""
    for name in names:
        if name.rstrip(" .").casefold() in {
            ".pyliz_backup_manifest.json",
            ".pyliz_ad_manifest.json",
        }:
            raise ValueError("Unsupported Pyliz backup manifest.")
