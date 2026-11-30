"""Operate on backup archives and record the completed actions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.core.os.snap import SnapshotBackupInfo, SnapshotCatalogue

from snappy.application.i18n import tr
from snappy.model.history import ActionCategory, ActionType, log_action

if TYPE_CHECKING:
    from pylizlib.core.os.snap.domain import SnapshotBackupCleanupPlan


def require_current_backup(catalogue: SnapshotCatalogue, backup: SnapshotBackupInfo) -> None:
    """Check that the selected backup still belongs to the configured folder."""
    if backup.path.parent != catalogue.settings.backup_path:
        raise ValueError(tr("The backup folder changed. Select a backup from the current folder."))


def restore_backup(catalogue: SnapshotCatalogue, backup: SnapshotBackupInfo) -> None:
    """Recheck the backup folder before restoring the selected archive."""
    require_current_backup(catalogue, backup)
    logger.info(f"Restoring backup {backup.file_name}...")
    catalogue.restore_backup(backup.path)
    log_action(ActionCategory.BACKUPS, ActionType.BACKUP_RESTORED, backup.file_name)
    logger.info("Backup restored successfully.")


def delete_backup(catalogue: SnapshotCatalogue, backup: SnapshotBackupInfo) -> None:
    """Recheck the backup folder before deleting the selected archive."""
    require_current_backup(catalogue, backup)
    logger.info(f"Deleting backup {backup.file_name}...")
    catalogue.delete_backup(backup.path)
    log_action(ActionCategory.BACKUPS, ActionType.BACKUP_DELETED, backup.file_name)
    logger.info("Backup deletion completed.")


def clear_managed_backups(catalogue: SnapshotCatalogue, plan: SnapshotBackupCleanupPlan) -> int:
    """Apply the confirmed plan and record the number of backups removed."""
    backup_path = plan.directory
    deleted_count = catalogue.clear_managed_backups(expected_plan=plan)
    logger.info(
        "Backup directory cleanup completed: {} file(s) deleted from {}", deleted_count, backup_path
    )
    log_action(
        ActionCategory.SETTINGS,
        ActionType.SETTINGS_BACKUP_CLEANED,
        f"path={backup_path}; deleted={deleted_count}",
    )
    return deleted_count
