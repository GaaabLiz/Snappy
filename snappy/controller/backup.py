from loguru import logger
from pylizlib.core.os.snap.domain import SnapshotBackupInfo
from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QDesktopServices
from qfluentwidgets import MessageBox

from snappy.application.i18n import tr
from snappy.model import backup_commands
from snappy.model.backup import BackupModel
from snappy.model.dashboard import DashboardModel
from snappy.model.history import ActionCategory, ActionType, log_action
from snappy.view.backup import BackupView


class BackupController(QObject):
    """Display backup data and route confirmed actions to the dashboard worker."""

    def __init__(self, dash_model: DashboardModel):
        """
        Initializes the BackupController.

        Args:
            dash_model (DashboardModel): Shared catalogue and operation flag.
        """
        super().__init__()
        self.dash_model = dash_model
        self.snap_catalogue = dash_model.snap_catalogue
        self.model = BackupModel()
        self.view = BackupView(self.model)

        self.view.signal_open_requested.connect(self.__handle_open)
        self.view.signal_restore_requested.connect(self.__handle_restore)
        self.view.signal_delete_requested.connect(self.__handle_delete)

    def update_data(self, backups: list[SnapshotBackupInfo]):
        """Display the backups already loaded by the dashboard worker."""
        self.model.set_backups(backups)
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
        """Confirm the restore and schedule it with a dashboard refresh."""
        w = MessageBox(
            tr("Confirm Restore"),
            tr("Are you sure you want to restore this backup? This will overwrite current data."),
            parent=self.view,
        )
        if not w.exec_():
            logger.debug("Backup restore cancelled by user.")
            return

        self.dash_model.run_heavy_operation(
            tr("Restore backup"),
            tr("Restoring backup"),
            lambda: backup_commands.restore_backup(self.snap_catalogue, backup),
            success_msg_title=tr("Backup restored"),
            success_msg=tr("The backup has been restored successfully."),
            error_msg_title=tr("Error"),
            error_msg_template=tr("An error occurred during restore: {error}"),
            update_dashboard=True,
        )

    def __handle_delete(self, backup: SnapshotBackupInfo):
        """Confirm the deletion and schedule it with a dashboard refresh."""
        w = MessageBox(
            tr("Confirm Delete"),
            tr("Are you sure you want to delete this backup? This action cannot be undone."),
            parent=self.view,
        )
        if not w.exec_():
            logger.debug("Backup deletion cancelled by user.")
            return

        self.dash_model.run_heavy_operation(
            tr("Delete backup"),
            tr("Deleting backup"),
            lambda: backup_commands.delete_backup(self.snap_catalogue, backup),
            success_msg_title=tr("Backup deleted"),
            success_msg=tr("The backup has been deleted successfully."),
            error_msg_title=tr("Error"),
            error_msg_template=tr("An error occurred during deletion: {error}"),
            update_dashboard=True,
        )
