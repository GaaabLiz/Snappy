from collections.abc import Callable
from pathlib import Path

from loguru import logger
from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.catalogue import (
    associations,
    backups,
    comparison,
    editing,
    installation,
    recovery,
    transfers,
)
from snappy.controller.client_paths import ensure_client_paths
from snappy.core.snap import BackupType, Snapshot
from snappy.model.catalogue.data import SnappySnapshotData
from snappy.model.catalogue.model import CatalogueModel
from snappy.model.dashboard import DashboardModel
from snappy.model.scripts.events import (
    CatalogueEventBridge as ScriptService,
)
from snappy.view.catalogue.catalogue import SnapshotCatalogueWidget
from snappy.view.util.confirmation import ConfirmationSection, confirm_operation


class CatalogueController:
    """Connect catalogue views and confirmations to background commands.

    The controller collects user choices. The dashboard schedules the commands
    that change the catalogue and publishes their outcomes.
    """

    def __init__(self, dash_model: DashboardModel, search_page_opener=None):
        """
        Initializes the CatalogueController.

        Args:
            dash_model (DashboardModel): The dashboard model, required for tracking global state
                and launching heavy operations.
            search_page_opener (Callable, optional): A callback function used to navigate to the
                search page, optionally scoped to a specific snapshot.
        """
        self.dash_model = dash_model
        self.scripts: ScriptService | None = None
        self.retained_tree_locks: Path | None = None
        self.script_history = None
        self.model = CatalogueModel()
        self.view = SnapshotCatalogueWidget(self.model)
        self.search_page_opener = search_page_opener

        self.comparison = comparison.ComparisonController(self)
        self.editing = editing.EditingController(self)
        self.transfers = transfers.TransfersController(self)
        self.installation = installation.InstallationController(self)
        self.recovery = recovery.RecoveryController(self)
        self.backups = backups.BackupsController(self)
        self.associations = associations.AssociationsController(self)

    @staticmethod
    def confirm(*args, **kwargs):
        return confirm_operation(*args, **kwargs)

    def install_snapshot(
        self, snap: Snapshot, *, on_done=None, is_active=lambda: True, script_chain=()
    ):
        self.installation.install_snapshot(
            snap, on_done=on_done, is_active=is_active, script_chain=script_chain
        )

    def create_manual_backup(
        self,
        snap: Snapshot,
        backup_type: BackupType,
        on_created: Callable[[object], None] | None = None,
    ):
        self.backups.create_manual_backup(snap, backup_type, on_created)

    def init(self):
        """
        Sets up signal-slot connections for the catalogue view.

        Connects UI interactions (buttons, context menus) to their respective handler methods.
        """
        self.view.signal_create_requested.connect(
            lambda: self.editing.open_config_dialog(False, None)
        )
        self.view.signal_import_requested.connect(self.transfers.import_zip)
        self.view.signal_export_catalogue_requested.connect(self.transfers.export_catalogue)
        self.view.signal_open_catalogue_folder_requested.connect(self.__open_catalogue_directory)
        self.view.signal_install_requested.connect(self.install_snapshot)
        self.view.signal_edit_requested.connect(self.editing.edit_snapshot)
        self.view.signal_delete_requested.connect(self.editing.delete_snapshot)
        self.view.signal_open_folder_requested.connect(self.__open_snap_directory)
        self.view.signal_review_local_requested.connect(self.comparison.review_local_changes)
        self.view.signal_duplicate_requested.connect(self.editing.duplicate_snapshot)
        self.view.signal_sort_requested.connect(self.view.sort)
        self.view.signal_search_internal_content_all.connect(self.__open_snapshot_searcher)
        self.view.signal_search_internal_content_single.connect(
            self.__open_snapshot_searcher_single
        )
        self.view.signal_export_request_snapshot.connect(self.transfers.export_snapshot)
        self.view.signal_export_request_assoc_folders.connect(
            self.transfers.export_snapshot_folders
        )
        self.view.signal_manual_backup_requested.connect(self.create_manual_backup)
        self.view.signal_verify_integrity_requested.connect(
            self.comparison.verify_snapshot_integrity
        )
        self.view.signal_retained_originals_requested.connect(
            self.recovery.manage_retained_originals
        )
        self.view.signal_delete_installed_folders_requested.connect(
            self.associations.delete_snap_installed_dirs
        )
        self.view.signal_open_assoc_folder_requested.connect(self.__open_associated_folder)

    def update_data(self, snapshot_data: SnappySnapshotData):
        """
        Updates the catalogue view with new snapshot data.

        Args:
            snapshot_data (SnappySnapshotData): The new snapshot data to display.
        """
        self.model.set_snapshots(
            snapshot_data.snapshot_list,
            snapshot_data.home_statistics,
            snapshot_data.backups,
            snapshot_data.associated_folder_availability,
            snapshot_data.installed_copy_paths,
            snapshot_data.unreadable_snapshots,
        )
        self.model.table_model.update_headers()
        self.view.set_unreadable_snapshots(snapshot_data.unreadable_snapshots)
        self.view.reload_data()

    def automatic_backup_section(
        self, enabled: bool, *, local: bool = False
    ) -> ConfirmationSection:
        title = tr("Backup")
        backup_path = self.dash_model.snap_catalogue.settings.backup_path
        if not enabled or backup_path is None:
            description = (
                tr(
                    "No backup of existing local destination folders "
                    "will be created before installation."
                )
                if local
                else tr(
                    "The current stored snapshot version will not be "
                    "backed up before the operation."
                )
            )
            return ConfirmationSection(title, description=description)
        description = (
            tr("The contents of existing local destination folders will be backed up here.")
            if local
            else tr(
                "The current stored snapshot version will be backed up here before the operation."
            )
        )
        return ConfirmationSection(title, [backup_path], description)

    @staticmethod
    def local_paths(snapshot: Snapshot) -> list[str]:
        return [association.original_path for association in snapshot.directories]

    def __open_snapshot_searcher(self):
        """
        Opens the search view to look for content across all snapshots.
        """
        if self.search_page_opener:
            self.search_page_opener(None)

    def __open_snapshot_searcher_single(self, snapshot: Snapshot):
        """
        Opens the search view restricted to a specific snapshot.

        Args:
            snapshot (Snapshot): The snapshot to restrict the search context to.
        """
        if self.search_page_opener:
            self.search_page_opener(snapshot)

    def __open_snap_directory(self, snap: Snapshot):
        """Locate the published snapshot directory in the worker before opening it."""

        def open_folder(path: Path | None):
            if path is None:
                UiUtils.show_message(
                    tr("Warning"), tr("This snapshot is no longer in the catalogue."), self.view
                )
                self.dash_model.update()
            else:
                self.open_directory(path)

        self.dash_model.run_heavy_operation(
            tr("Open folder"),
            tr("Reading the catalogue..."),
            lambda: self.dash_model.snap_catalogue.get_snap_directory_path(snap),
            on_result=open_folder,
            update_dashboard=False,
            error_msg_title=tr("Warning"),
        )

    def __open_catalogue_directory(self):
        """
        Opens the main catalogue directory in the system's file explorer.
        """
        path = app_settings.get(AppSettings.catalogue_path)
        self.open_directory(Path(path))

    def open_directory(self, path: Path):
        """
        Opens the specified directory path in the system's file explorer.

        Args:
            path (Path): The directory path to open.
        """
        logger.debug(f"Opening directory {path}")
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            UiUtils.show_message(
                tr("Warning"), tr("The folder no longer exists in {path}", path=path.__str__())
            )

    def __open_associated_folder(self, snap: Snapshot, folder_id: str):
        """Open the current profile's mapped folder for a shared snapshot."""

        def open_mapped(paths: dict[str, Path]):
            path = paths.get(folder_id)
            if path is None:
                UiUtils.show_message(
                    tr("Warning"),
                    tr("No local folder is configured for this snapshot folder."),
                    self.view,
                )
                return
            self.open_directory(path)

        ensure_client_paths(self.dash_model, self.view, snap, open_mapped)
