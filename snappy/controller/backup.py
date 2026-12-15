from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.core.os.snap import BackupType, Snapshot, SnapshotBackupInfo
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.domain.script_definitions import EventType as Trigger
from snappy.model import backup_commands
from snappy.model.backup import BackupModel
from snappy.model.dashboard import DashboardModel
from snappy.model.history import ActionCategory, ActionType, log_action
from snappy.model.script_management.event_bridge import (
    CatalogueEventBridge as ScriptService,
)
from snappy.model.script_management.event_bridge import (
    CatalogueEventRequest as ScriptEvent,
)
from snappy.model.script_management.event_bridge import (
    with_catalogue_event as with_script_event,
)
from snappy.view.backup import BackupView
from snappy.view.util.confirmation import ConfirmationSection, confirm_operation

if TYPE_CHECKING:
    from pylizlib.core.os.snap import SnapshotRestorePlan


class BackupController(QObject):
    """Display backup data and route confirmed actions to the dashboard worker."""

    def __init__(
        self,
        dash_model: DashboardModel,
        create_backup: Callable[[Snapshot, BackupType, Callable[[object], None]], None],
    ):
        """
        Initializes the BackupController.

        Args:
            dash_model (DashboardModel): Shared catalogue and operation flag.
        """
        super().__init__()
        self.dash_model = dash_model
        self.scripts: ScriptService | None = None
        self.snap_catalogue = dash_model.snap_catalogue
        self.model = BackupModel()
        self.view = BackupView(self.model)

        self.view.signal_create_requested.connect(
            lambda snapshot, backup_type: create_backup(
                snapshot, backup_type, lambda _: self.view.reveal_new_backup(snapshot.id)
            )
        )
        self.view.signal_open_requested.connect(self.__handle_open)
        self.view.signal_restore_requested.connect(self.__handle_restore)
        self.view.signal_recover_requested.connect(self.__handle_recover)
        self.view.signal_delete_requested.connect(self.__handle_delete)

    def update_data(
        self, backups: list[SnapshotBackupInfo], snapshots: list[Snapshot] | None = None
    ):
        """Display the backups already loaded by the dashboard worker."""
        self.model.set_backups(backups)
        self.view.set_snapshots(snapshots or [])
        self.view.reload_data()

    def __handle_open(self, backup: SnapshotBackupInfo):
        """
        Opens the directory containing the specified backup in the system's file explorer.

        Args:
            backup (SnapshotBackupInfo): Information about the backup to locate.
        """
        logger.info(f"Opening backup folder in file system: {backup.file_name}")
        try:
            backup_commands.require_current_backup(self.snap_catalogue, backup)
            folder = backup.path.parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
            log_action(ActionCategory.BACKUPS, ActionType.BACKUP_OPENED_IN_FINDER, backup.file_name)
        except Exception as e:
            logger.error(f"Error opening backup folder: {e}")

    def __handle_restore(self, backup: SnapshotBackupInfo):
        self.__preview_restore(backup)

    def __handle_recover(self, backup: SnapshotBackupInfo):
        directory = QFileDialog.getExistingDirectory(self.view, tr("Recover in another folder"))
        if directory:
            self.__preview_restore(backup, Path(directory))

    def __preview_restore(
        self, backup: SnapshotBackupInfo, alternative_directory: Path | None = None
    ):
        catalogue = self.snap_catalogue
        if (
            alternative_directory is None
            and backup.backup_type == BackupType.ASSOCIATED_DIRECTORIES
            and catalogue.settings.client_state_directory is not None
            and self.dash_model.cached_data is not None
        ):
            snapshot = next(
                (
                    item
                    for item in self.dash_model.cached_data.snapshots
                    if item.id == backup.snapshot_id
                ),
                None,
            )
            if snapshot is not None:
                ensure_client_paths(
                    self.dash_model,
                    self.view,
                    snapshot,
                    lambda _paths: self.__prepare_restore(backup, alternative_directory),
                )
                return
        self.__prepare_restore(backup, alternative_directory)

    def __prepare_restore(self, backup: SnapshotBackupInfo, alternative_directory: Path | None):
        title = tr("Recover in another folder") if alternative_directory else tr("Restore backup")
        error_message = tr("An error occurred during restore: {error}")

        def confirm(plan: SnapshotRestorePlan):
            archive_date = (
                tr("Created on {date}.", date=plan.archive_created_at)
                if plan.archive_created_at
                else ""
            )
            sections = [
                ConfirmationSection(tr("Source archive"), [plan.archive_path], archive_date)
            ]
            if plan.backup_type == BackupType.SNAPSHOT_DIRECTORY:
                snapshot = plan.snapshot_name or plan.snapshot_id
                description = tr(
                    "You are about to restore the snapshot “{name}” in the catalogue.",
                    name=snapshot,
                )
                if plan.snapshot_version:
                    sections.append(
                        ConfirmationSection(tr("Stored version"), [plan.snapshot_version])
                    )
            elif alternative_directory is not None:
                description = tr(
                    "You are about to recover the local folders for “{name}” in another folder.",
                    name=plan.snapshot_id,
                )
            else:
                description = tr(
                    "You are about to restore the local folders for “{name}”.",
                    name=plan.snapshot_id,
                )

            create = []
            replace = []
            for target in plan.targets:
                source = target.original_path
                path = (
                    f"{source} → {target.path}"
                    if alternative_directory and source
                    else str(target.path)
                )
                (replace if target.replaces_existing else create).append(path)
            if replace:
                sections.append(ConfirmationSection(tr("Destinations to replace"), replace))
            if create:
                sections.append(ConfirmationSection(tr("Destinations to create"), create))

            if confirm_operation(
                self.view,
                title,
                description,
                tr("Recover") if alternative_directory else tr("Restore"),
                sections,
            ):
                self.dash_model.run_heavy_operation(
                    title,
                    tr("Restoring backup"),
                    partial(backup_commands.restore_backup, self.snap_catalogue, backup, plan),
                    success_msg_title=tr("Backup restored"),
                    success_msg=tr("The backup has been restored successfully."),
                    update_dashboard=True,
                    error_msg_template=error_message,
                )

        self.dash_model.run_heavy_operation(
            title,
            tr("Reading backup preview…"),
            partial(
                backup_commands.plan_restore, self.snap_catalogue, backup, alternative_directory
            ),
            on_result=confirm,
            update_dashboard=False,
            error_msg_template=error_message,
        )

    def __handle_delete(self, backup: SnapshotBackupInfo):
        """Confirm the deletion and schedule it with a dashboard refresh."""
        if not confirm_operation(
            self.view,
            tr("Delete backup"),
            tr("This archive will be permanently deleted."),
            tr("Delete"),
            [ConfirmationSection(tr("Archive to delete"), [backup.path])],
        ):
            return

        self.dash_model.run_heavy_operation(
            tr("Delete backup"),
            tr("Deleting backup"),
            with_script_event(
                self.scripts,
                self.snap_catalogue,
                ScriptEvent(
                    Trigger.BACKUP_DELETED,
                    self.snap_catalogue.path_catalogue,
                    backup.snapshot_id,
                    archive=backup.path,
                ),
                partial(backup_commands.delete_backup, self.snap_catalogue, backup),
            ),
            success_msg_title=tr("Backup deleted"),
            success_msg=tr("The backup has been deleted successfully."),
            error_msg_title=tr("Error"),
            error_msg_template=tr("An error occurred during deletion: {error}"),
            update_dashboard=True,
        )
