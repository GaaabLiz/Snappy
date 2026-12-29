"""Operate on backup archives and record the completed actions."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger

from snappy.core.snap import SnapshotBackupInfo, SnapshotCatalogue

if TYPE_CHECKING:
    from snappy.core.snap.domain import SnapshotBackupCleanupPlan, SnapshotRestorePlan


from collections.abc import Callable
from dataclasses import dataclass

from snappy.core.history import ActionCategory, ActionType


@dataclass(frozen=True)
class BackupCommands:
    tr: Callable[..., str]
    log_action: Callable[[ActionCategory, ActionType, str], None]

    def require_current_backup(
        self, catalogue: SnapshotCatalogue, backup: SnapshotBackupInfo
    ) -> None:
        """Check that the selected backup still belongs to the configured folder."""
        if backup.path.parent != catalogue.settings.backup_path:
            raise ValueError(
                self.tr("The backup folder changed. Select a backup from the current folder.")
            )

    def plan_restore(
        self,
        catalogue: SnapshotCatalogue,
        backup: SnapshotBackupInfo,
        alternative_directory: Path | None,
    ) -> SnapshotRestorePlan:
        """Prepare a preview for an archive in the selected backup directory."""
        self.require_current_backup(catalogue, backup)
        return catalogue.get_restore_plan(backup.path, alternative_directory=alternative_directory)

    def restore_backup(
        self, catalogue: SnapshotCatalogue, backup: SnapshotBackupInfo, plan: SnapshotRestorePlan
    ) -> None:
        """Execute the preview accepted by the user."""
        self.require_current_backup(catalogue, backup)
        catalogue.restore_backup_from_plan(plan)
        self.log_action(ActionCategory.BACKUPS, ActionType.BACKUP_RESTORED, backup.file_name)
        logger.info("Backup restored successfully.")

    def delete_backup(self, catalogue: SnapshotCatalogue, backup: SnapshotBackupInfo) -> None:
        """Recheck the backup folder before deleting the selected archive."""
        self.require_current_backup(catalogue, backup)
        logger.info(f"Deleting backup {backup.file_name}...")
        catalogue.delete_backup(backup.path)
        self.log_action(ActionCategory.BACKUPS, ActionType.BACKUP_DELETED, backup.file_name)
        logger.info("Backup deletion completed.")

    def clear_managed_backups(
        self, catalogue: SnapshotCatalogue, plan: SnapshotBackupCleanupPlan
    ) -> int:
        """Apply the confirmed plan and record the number of backups removed."""
        backup_path = plan.directory
        deleted_count = catalogue.clear_managed_backups(expected_plan=plan)
        logger.info(
            "Backup directory cleanup completed: {} file(s) deleted from {}",
            deleted_count,
            backup_path,
        )
        self.log_action(
            ActionCategory.SETTINGS,
            ActionType.SETTINGS_BACKUP_CLEANED,
            f"path={backup_path}; deleted={deleted_count}",
        )
        return deleted_count
