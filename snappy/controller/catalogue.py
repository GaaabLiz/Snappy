from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.core.os.snap import BackupType, Snapshot, SnapshotInstallationPlan
from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox

from snappy.application.app import AppSettings, app, app_settings
from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.domain.data import DuplicateMode, SnappySnapshotData, SnapshotFormData
from snappy.domain.script_definitions import EventType as Trigger
from snappy.model import catalogue_commands, catalogue_transfer
from snappy.model.associated_folders import (
    get_associated_folders_to_delete,
    get_installation_plan,
)
from snappy.model.catalogue import CatalogueModel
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
from snappy.model.script_management.execution_tree_versions import (
    delete_catalogue_retained_original,
    retained_tree_exclusion_entries,
)
from snappy.view.catalogue import RetainedOriginalsDialog, SnapshotCatalogueWidget
from snappy.view.catalogue_imp_dialog import DialogConfig
from snappy.view.catalogue_snapshot_comparison import SnapshotComparisonDialog
from snappy.view.common.dialogs import choose_item
from snappy.view.util.confirmation import ConfirmationSection, confirm_operation

if TYPE_CHECKING:
    from pylizlib.core.os.snap import SnapshotComparisonReport, SnapshotModifiedFile
    from pylizlib.core.os.snap.operations.sync import SnapshotSyncPlan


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
        self.model = CatalogueModel()
        self.view = SnapshotCatalogueWidget(self.model)
        self.search_page_opener = search_page_opener

    def init(self):
        """
        Sets up signal-slot connections for the catalogue view.

        Connects UI interactions (buttons, context menus) to their respective handler methods.
        """
        self.view.signal_create_requested.connect(lambda: self.__open_config_dialog(False, None))
        self.view.signal_import_requested.connect(self.__import_zip)
        self.view.signal_export_catalogue_requested.connect(self.__export_catalogue)
        self.view.signal_open_catalogue_folder_requested.connect(self.__open_catalogue_directory)
        self.view.signal_install_requested.connect(self.install_snapshot)
        self.view.signal_edit_requested.connect(self.__edit_snapshot)
        self.view.signal_delete_requested.connect(self.__delete_snapshot)
        self.view.signal_open_folder_requested.connect(self.__open_snap_directory)
        self.view.signal_review_local_requested.connect(self.__review_local_changes)
        self.view.signal_duplicate_requested.connect(self.__duplicate_snapshot)
        self.view.signal_sort_requested.connect(self.view.sort)
        self.view.signal_search_internal_content_all.connect(self.__open_snapshot_searcher)
        self.view.signal_search_internal_content_single.connect(
            self.__open_snapshot_searcher_single
        )
        self.view.signal_export_request_snapshot.connect(self.__export_snapshot)
        self.view.signal_export_request_assoc_folders.connect(self.__export_snapshot_folders)
        self.view.signal_manual_backup_requested.connect(self.create_manual_backup)
        self.view.signal_verify_integrity_requested.connect(self.__verify_snapshot_integrity)
        self.view.signal_retained_originals_requested.connect(self.__manage_retained_originals)
        self.view.signal_delete_installed_folders_requested.connect(
            self.__delete_snap_installed_dirs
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

    def __automatic_backup_section(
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

    def __pre_update_local_backup_section(self, catalogue, enabled: bool) -> ConfirmationSection:
        """Describe whether the update will archive existing live association folders."""
        title = tr("Pre-update backup: local folders")
        backup_path = catalogue.settings.backup_path
        if not enabled or backup_path is None:
            return ConfirmationSection(
                title,
                description=tr(
                    "Existing local folders will not be backed up before updating the snapshot."
                ),
            )
        return ConfirmationSection(
            title,
            [backup_path],
            tr("Existing local folders will be backed up here before updating the snapshot."),
        )

    @staticmethod
    def __local_paths(snapshot: Snapshot) -> list[str]:
        return [association.original_path for association in snapshot.directories]

    def __open_config_dialog(self, edit_mode: bool, snap: Snapshot | None = None):
        """
        Opens a dialog for creating or editing a snapshot configuration.

        Args:
            edit_mode (bool): True if editing an existing snapshot, False if creating a new one.
            snap (Snapshot | None): The snapshot to edit if edit_mode is True, otherwise None.
        """
        self.__open_config_dialog_with_paths(edit_mode, snap, None)

    def __open_config_dialog_with_paths(
        self,
        edit_mode: bool,
        snap: Snapshot | None,
        client_paths: dict[str, Path] | None,
    ):
        dialog_snapshot = snap
        if snap is not None and client_paths is not None:
            dialog_snapshot = snap.clone()
            for association in dialog_snapshot.directories:
                if association.folder_id in client_paths:
                    association.original_path = str(client_paths[association.folder_id])
        dialog = DialogConfig(
            self.dash_model.cached_data,
            edit_mode,
            dialog_snapshot,
            catalogue_path=self.dash_model.snap_catalogue.path_catalogue,
        )
        try:
            if not dialog.exec():
                return
            form = dialog.output_data
            if form is None:
                return
            catalogue = self.dash_model.snap_catalogue
            destination = catalogue.path_catalogue / form["id"]
            sections = []
            if edit_mode:
                if snap is None:
                    return
                op_name = tr("Modify configuration")
                op_desc = tr("Modifying configuration")
                sections.append(
                    self.__automatic_backup_section(catalogue.settings.bck_before_modify_enabled)
                )
                sections.append(ConfirmationSection(tr("Stored snapshot"), [destination]))
                if form["directories_changed"]:
                    original_paths = (
                        [str(client_paths[item.folder_id]) for item in snap.directories]
                        if client_paths is not None
                        else self.__local_paths(snap)
                    )
                    removed = [path for path in original_paths if path not in form["directories"]]
                    added = [path for path in form["directories"] if path not in original_paths]
                    if removed:
                        sections.append(ConfirmationSection(tr("Stored copies to remove"), removed))
                    if added:
                        sections.append(ConfirmationSection(tr("Folders to capture"), added))
                description = tr("You are about to save changes to “{name}”.", name=snap.name)
                button = tr("Save")

                def action():
                    catalogue_commands.edit_snapshot(
                        catalogue, snap, form, retained_tree_locks=self.retained_tree_locks
                    )

                success_title = tr("Configuration modified")
                success_message = tr("The configuration has been modified successfully.")
            else:
                op_name = tr("Create configuration")
                op_desc = tr("Creating configuration")
                if form["directories"]:
                    sections.append(
                        ConfirmationSection(tr("Folders to capture"), form["directories"])
                    )
                sections.append(ConfirmationSection(tr("Catalogue destination"), [destination]))
                description = tr(
                    "You are about to create the snapshot “{name}”.", name=form["name"]
                )
                button = tr("Create")

                def action():
                    catalogue_commands.create_snapshot(
                        catalogue, form, retained_tree_locks=self.retained_tree_locks
                    )

                success_title = tr("Snapshot created")
                success_message = tr("The snapshot has been created successfully.")

            if not confirm_operation(self.view, op_name, description, button, sections):
                return

            self.dash_model.run_heavy_operation(
                op_name,
                op_desc,
                with_script_event(
                    self.scripts,
                    catalogue,
                    ScriptEvent(
                        Trigger.SNAPSHOT_EDITED if edit_mode else Trigger.SNAPSHOT_CREATED,
                        catalogue.path_catalogue,
                        snap.id if edit_mode and snap else form["id"],
                        form["name"],
                    ),
                    action,
                ),
                success_msg_title=success_title,
                success_msg=success_message,
                update_dashboard=True,
            )
        except Exception as e:
            logger.error(f"Error executing dialog: {e}")

    def __import_zip(self, single_snapshot: bool):
        """Import the selected archive with the chosen catalogue workflow."""
        filename, _ = QFileDialog.getOpenFileName(
            self.view, tr("Select a ZIP archive"), str(app.path), tr("ZIP archives (*.zip)")
        )
        if not filename:
            return
        archive = Path(filename)
        catalogue = self.dash_model.snap_catalogue

        description = (
            tr("Import one snapshot. Its ID must be new to the catalogue.")
            if single_snapshot
            else tr("Import snapshots from this archive. Existing snapshot IDs will be skipped.")
        )
        if not confirm_operation(
            self.view,
            tr("Import ZIP"),
            description,
            tr("Import"),
            [
                ConfirmationSection(tr("Source archive"), [archive]),
                ConfirmationSection(tr("Catalogue destination"), [catalogue.path_catalogue]),
            ],
        ):
            return

        self.dash_model.run_heavy_operation(
            tr("Import ZIP"),
            tr("Importing archive"),
            partial(
                catalogue_transfer.import_archive,
                catalogue,
                archive,
                single_snapshot=single_snapshot,
            ),
            show_result_message=True,
            update_dashboard=True,
        )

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

    def install_snapshot(self, snap: Snapshot, *, on_done=None, is_active=lambda: True):
        """Map this profile's folders, then prepare the installation confirmation."""
        catalogue = self.dash_model.snap_catalogue
        if on_done and not is_active():
            on_done(None, cancelled=True)
            return
        incomplete = (lambda error: on_done(error, cancelled=error is None)) if on_done else None
        ensure_client_paths(
            self.dash_model,
            self.view,
            snap,
            lambda _paths: self.__prepare_snapshot_install(snap, catalogue, on_done, is_active),
            on_incomplete=incomplete,
            is_active=is_active,
        )

    def __prepare_snapshot_install(self, snap: Snapshot, catalogue, on_done, is_active):
        """Read and validate the mapped destinations before confirming installation."""
        logger.debug(f"Installation requested for {snap.name}")

        incomplete = (lambda error: on_done(error, cancelled=error is None)) if on_done else None

        def confirm(confirmed: SnapshotInstallationPlan):
            if not is_active():
                if incomplete:
                    incomplete(None)
                return
            if self.dash_model.snap_catalogue is not catalogue:
                error = ValueError(tr("The selected catalogue changed while waiting"))
                if incomplete:
                    incomplete(error)
                else:
                    UiUtils.show_message(tr("Installation error"), str(error))
                return
            if confirmed.clear_destination:
                heading = tr("Replace folders")
                effect = tr("The snapshot will replace the entire contents of these folders.")
            else:
                heading = tr("Merge folders")
                effect = tr(
                    "Matching files and folders at the top level will be replaced. "
                    "Other contents will be kept."
                )
            if (
                not confirm_operation(
                    self.view,
                    tr("Install snapshot"),
                    tr(
                        "You are about to install the snapshot “{name}” on this computer.",
                        name=snap.name,
                    ),
                    tr("Install"),
                    [
                        self.__automatic_backup_section(
                            catalogue.settings.bck_before_install_enabled, local=True
                        ),
                        ConfirmationSection(heading, confirmed.paths, effect),
                    ],
                )
                or not is_active()
            ):
                if incomplete:
                    incomplete(None)
                return

            self.dash_model.run_heavy_operation(
                tr("Install configuration"),
                tr("Installing configuration"),
                with_script_event(
                    self.scripts,
                    catalogue,
                    ScriptEvent(
                        Trigger.SNAPSHOT_INSTALLED,
                        catalogue.path_catalogue,
                        snap.id,
                        snap.name,
                        confirmed.associations,
                    ),
                    partial(catalogue_commands.install_snapshot, catalogue, snap, confirmed),
                ),
                success_msg_title=tr("Configuration installed"),
                success_msg=tr("The configuration has been installed successfully."),
                error_msg_title=tr("Installation error"),
                on_result=(lambda _: on_done(None)) if on_done else None,
                on_incomplete=incomplete,
                is_cancelled=(lambda: not is_active()) if on_done else None,
            )

        self.dash_model.run_heavy_operation(
            tr("Install configuration"),
            tr("Checking associated folders..."),
            lambda: get_installation_plan(catalogue, snap.id),
            on_result=confirm,
            on_incomplete=incomplete,
            is_cancelled=(lambda: not is_active()) if on_done else None,
            update_dashboard=False,
            error_msg_title=tr("Installation error"),
            error_msg_template=tr("Check the installation destinations and try again.\n\n{error}"),
        )

    def __edit_snapshot(self, snap: Snapshot):
        """
        Initiates the process to edit an existing snapshot configuration.

        Args:
            snap (Snapshot): The snapshot to edit.
        """

        def open_editor(paths: dict[str, Path]):
            try:
                self.__open_config_dialog_with_paths(True, snap, paths)
            except Exception as error:
                UiUtils.show_message(
                    tr("Edit error"),
                    tr("An error occurred during editing: {error}", error=str(error)),
                )

        try:
            ensure_client_paths(self.dash_model, self.view, snap, open_editor)
        except Exception as error:
            UiUtils.show_message(
                tr("Edit error"),
                tr("An error occurred during editing: {error}", error=str(error)),
            )

    def __delete_snapshot(self, snap: Snapshot):
        """
        Prompts the user to confirm, then deletes the specified snapshot.

        Args:
            snap (Snapshot): The snapshot to delete.
        """
        logger.debug(f"Deletion requested for {snap.name}")
        try:
            catalogue = self.dash_model.snap_catalogue
            sections = [
                self.__automatic_backup_section(catalogue.settings.bck_before_delete_enabled),
                ConfirmationSection(
                    tr("Stored snapshot to delete"),
                    [catalogue.path_catalogue / snap.folder_name],
                ),
            ]
            if local_sources := self.__local_paths(snap):
                sections.append(
                    ConfirmationSection(
                        tr("Captured copies to delete"),
                        local_sources,
                        tr("These are the original paths of the copies stored in the snapshot."),
                    )
                )
            if not confirm_operation(
                self.view,
                tr("Delete configuration"),
                tr(
                    "You are about to remove the snapshot “{name}” from the catalogue. "
                    "Local folders will be kept.",
                    name=snap.name,
                ),
                tr("Delete"),
                sections,
            ):
                return

            self.dash_model.run_heavy_operation(
                tr("Delete configuration"),
                tr("Deleting configuration"),
                with_script_event(
                    self.scripts,
                    catalogue,
                    ScriptEvent(
                        Trigger.SNAPSHOT_DELETED, catalogue.path_catalogue, snap.id, snap.name
                    ),
                    partial(catalogue_commands.delete_snapshot, catalogue, snap),
                ),
                success_msg_title=tr("Configuration deleted"),
                success_msg=tr("The configuration has been deleted successfully."),
                update_dashboard=True,
            )
        except Exception as e:
            logger.error(f"Error during delete process: {e}")

    def __open_snap_directory(self, snap: Snapshot):
        """Locate the published snapshot directory in the worker before opening it."""

        def open_folder(path: Path | None):
            if path is None:
                UiUtils.show_message(
                    tr("Warning"), tr("This snapshot is no longer in the catalogue."), self.view
                )
                self.dash_model.update()
            else:
                self.__open_directory(path)

        self.dash_model.run_heavy_operation(
            tr("Open folder"),
            tr("Reading the catalogue..."),
            lambda: self.dash_model.snap_catalogue.get_snap_directory_path(snap),
            on_result=open_folder,
            update_dashboard=False,
            error_msg_title=tr("Warning"),
        )

    def __manage_retained_originals(self):
        """Load preserved PylizLib originals away from the GUI thread."""

        def show_dialog(records):
            dialog = RetainedOriginalsDialog(records, self.view)
            dialog.signal_open_requested.connect(self.__open_retained_original)
            dialog.signal_delete_requested.connect(partial(self.__delete_retained_original, dialog))
            dialog.signal_forget_requested.connect(
                partial(self.__forget_retained_original_reference, dialog)
            )
            dialog.signal_refresh_requested.connect(
                partial(self.__refresh_retained_originals, dialog)
            )
            dialog.exec()

        self.dash_model.run_heavy_operation(
            tr("Retained original copies"),
            tr("Loading retained copies..."),
            self.dash_model.snap_catalogue.inspect_retained_originals,
            update_dashboard=False,
            error_msg_title=tr("Could not read retained copies"),
            on_result=show_dialog,
        )

    def __open_retained_original(self, record):
        """Open the containing directory of one selected preserved copy."""
        self.__open_directory(record.retained_path.parent)

    def __delete_retained_original(self, dialog, record):
        """Confirm and remove one selected copy, then refresh the open dialog."""
        retained_path = record.retained_path
        if not confirm_operation(
            self.view,
            tr("Delete retained copy"),
            tr("Deleting this retained copy cannot be undone. Continue?"),
            tr("Delete retained copy"),
            [
                ConfirmationSection(
                    tr("Retained copy path:"),
                    [retained_path],
                ),
                ConfirmationSection(tr("Current destination:"), [record.original_path]),
            ],
        ):
            return

        catalogue = self.dash_model.snap_catalogue

        locks = self.retained_tree_locks

        def delete_and_refresh():
            if locks is None:
                catalogue.delete_retained_original(record.record_id)
            else:
                delete_catalogue_retained_original(catalogue, record.record_id, locks=locks)
            return catalogue.inspect_retained_originals()

        self.dash_model.run_heavy_operation(
            tr("Delete retained copy"),
            tr("Deleting retained copy..."),
            delete_and_refresh,
            success_msg_title=tr("Retained copy deleted."),
            success_msg=tr("Retained copy deleted."),
            update_dashboard=False,
            error_msg_title=tr("Could not delete retained copy"),
            error_msg_template=tr("The retained copy was kept. Error: {error}"),
            on_result=dialog.set_records,
        )

    def __forget_retained_original_reference(self, dialog, record):
        """Remove one stale registry reference without changing any files on disk."""
        if not confirm_operation(
            self.view,
            tr("Remove registry reference"),
            tr("Removing this reference leaves files untouched. Continue?"),
            tr("Remove registry reference"),
            [
                ConfirmationSection(tr("Retained copy path:"), [record.retained_path]),
                ConfirmationSection(tr("Current destination:"), [record.original_path]),
            ],
        ):
            return

        catalogue = self.dash_model.snap_catalogue

        def forget_and_refresh():
            catalogue.forget_retained_original_reference(record.record_id)
            return catalogue.inspect_retained_originals()

        self.dash_model.run_heavy_operation(
            tr("Remove registry reference"),
            tr("Removing registry reference..."),
            forget_and_refresh,
            success_msg_title=tr("Registry reference removed."),
            success_msg=tr("Registry reference removed. The files on disk were left unchanged."),
            update_dashboard=False,
            error_msg_title=tr("Could not remove registry reference"),
            error_msg_template=tr("The registry reference was kept. Error: {error}"),
            on_result=dialog.set_records,
        )

    def __refresh_retained_originals(self, dialog):
        """Recheck retained-copy identities after a drive or permission change."""
        self.dash_model.run_heavy_operation(
            tr("Retained original copies"),
            tr("Refreshing retained-copy status..."),
            self.dash_model.snap_catalogue.inspect_retained_originals,
            update_dashboard=False,
            error_msg_title=tr("Could not read retained copies"),
            on_result=dialog.set_records,
        )

    def __edit_duplicate_form(
        self,
        snap: Snapshot,
        draft: SnapshotFormData,
        local_paths: dict[str, Path] | None = None,
    ) -> SnapshotFormData | None:
        seed = snap.clone()
        seed.id = draft["id"]
        seed.name = draft["name"]
        if local_paths is not None:
            for association in seed.directories:
                if association.folder_id in local_paths:
                    association.original_path = str(local_paths[association.folder_id])
        dialog = DialogConfig(
            self.dash_model.cached_data,
            False,
            seed,
            parent=self.view,
            catalogue_path=self.dash_model.snap_catalogue.path_catalogue,
        )
        if not dialog.exec() or dialog.output_data is None:
            return None

        form = dialog.output_data
        # Keep the original values and apply explicit changes and enum removals.
        custom_data = draft["custom_data"] | form["custom_data"]
        for key in form.get("custom_data_remove", ()):
            custom_data.pop(key, None)
        return {**form, "custom_data": custom_data}

    def __review_local_changes(self, snap: Snapshot):
        catalogue = self.dash_model.snap_catalogue
        ensure_client_paths(
            self.dash_model,
            self.view,
            snap,
            lambda _paths: self.__compare_local_changes(snap, catalogue),
        )

    def __compare_local_changes(self, snap: Snapshot, catalogue):

        def compare() -> tuple["SnapshotComparisonReport", Path]:
            report = catalogue.compare_snapshot_with_local(snap.id, include_text_previews=False)
            snapshot_path = catalogue.get_snap_directory_path(snap)
            if snapshot_path is None:
                raise FileNotFoundError(tr("This snapshot is no longer in the catalogue."))
            return report, snapshot_path

        def show_review(result: tuple["SnapshotComparisonReport", Path]):
            report, snapshot_path = result
            dialog = SnapshotComparisonDialog(report, self.view, snapshot_path=snapshot_path)

            def open_file(folder_id: str, entry: "SnapshotModifiedFile"):
                dialog.set_file_diff_loading(True)
                started = self.dash_model.run_heavy_operation(
                    tr("File differences"),
                    tr("Loading file differences…"),
                    partial(
                        catalogue.compare_snapshot_file_with_local,
                        snap.id,
                        folder_id,
                        entry.relative_path,
                    ),
                    on_result=dialog.show_file_diff,
                    update_dashboard=False,
                    error_msg_title=tr("Comparison error"),
                )
                if not started:
                    dialog.finish_file_diff()

            dialog.file_diff_requested.connect(open_file)
            completed = self.dash_model.signal_on_update_complete
            completed.connect(dialog.finish_file_diff)
            try:
                update_requested = dialog.exec()
            finally:
                completed.disconnect(dialog.finish_file_diff)
            if update_requested:
                self.__update_assoc_dirs_from_installed(snap)

        self.dash_model.run_heavy_operation(
            tr("Update / Compare"),
            tr("Comparing captured and local files…"),
            compare,
            on_result=show_review,
            update_dashboard=False,
            error_msg_title=tr("Comparison error"),
        )

    def __verify_snapshot_integrity(self, snap: Snapshot):
        """Verify a snapshot on a worker and report success or failure to the user."""
        catalogue = self.dash_model.snap_catalogue

        def show_success(_result):
            log_action(
                ActionCategory.CATALOGUE,
                ActionType.CATALOGUE_INTEGRITY_VERIFIED,
                snap.name,
            )
            InfoBar.success(
                title=tr("Snapshot integrity verified"),
                content=tr("The integrity of snapshot “{name}” was verified.", name=snap.name),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP_RIGHT,
                duration=5000,
                parent=self.view,
            )

        self.dash_model.run_heavy_operation(
            tr("Verify integrity"),
            tr("Verifying snapshot integrity…"),
            partial(catalogue.verify_snapshot_integrity, snap.id),
            update_dashboard=False,
            error_msg_title=tr("Integrity verification failed"),
            error_msg_template=(
                tr("Snapshot “{name}” failed integrity verification.", name=snap.name)
                + "\n\n{error}"
            ),
            on_result=show_success,
        )

    def __duplicate_snapshot(self, snap: Snapshot, mode: DuplicateMode):
        if mode is DuplicateMode.CAPTURED:
            self.__duplicate_snapshot_with_paths(snap, mode, None)
            return
        ensure_client_paths(
            self.dash_model,
            self.view,
            snap,
            lambda paths: self.__duplicate_snapshot_with_paths(snap, mode, paths),
        )

    def __duplicate_snapshot_with_paths(
        self,
        snap: Snapshot,
        mode: DuplicateMode,
        local_paths: dict[str, Path] | None,
    ):
        catalogue = self.dash_model.snap_catalogue
        title = tr("Duplicate configuration")
        sections = []
        form = None
        if mode is not DuplicateMode.CAPTURED:
            form = catalogue_commands.local_duplicate_form(catalogue, snap, local_paths=local_paths)
            if mode is DuplicateMode.LOCAL_MANUAL:
                form = self.__edit_duplicate_form(snap, form, local_paths)
                if form is None:
                    return
            sections.append(ConfirmationSection(tr("Folders to capture"), form["directories"]))
            description = tr("Create “{name}” from the selected local folders.", name=form["name"])
        else:
            description = tr(
                "Create a new snapshot from the captured copy of {name}.", name=snap.name
            )
        sections.append(
            ConfirmationSection(tr("Catalogue destination"), [catalogue.path_catalogue])
        )
        if not confirm_operation(self.view, title, description, tr("Duplicate"), sections):
            return
        self.dash_model.run_heavy_operation(
            title,
            tr("Duplicating configuration"),
            with_script_event(
                self.scripts,
                catalogue,
                ScriptEvent(
                    Trigger.SNAPSHOT_DUPLICATED,
                    catalogue.path_catalogue,
                    form["id"] if form else snap.id,
                    form["name"] if form else snap.name,
                    source_snapshot_id=snap.id,
                ),
                partial(
                    catalogue_commands.duplicate_snapshot,
                    catalogue,
                    snap,
                    local_form=form,
                    retained_tree_locks=self.retained_tree_locks,
                ),
            ),
            success_msg_title=tr("Configuration duplicated"),
            success_msg=tr("The configuration has been duplicated successfully."),
            error_msg_title=tr("Duplication error"),
        )

    def __export_catalogue(self):
        title = tr("Export catalogue")
        filename, _ = QFileDialog.getSaveFileName(
            self.view,
            title,
            str(Path(app.path) / "catalogue_export.zip"),
            tr("ZIP archives (*.zip)"),
        )
        if not filename:
            return

        catalogue = self.dash_model.snap_catalogue
        if not confirm_operation(
            self.view,
            title,
            tr("Write a ZIP containing the snapshots stored in the catalogue."),
            tr("Export"),
            [
                ConfirmationSection(tr("Source catalogue"), [catalogue.path_catalogue]),
                ConfirmationSection(tr("Destination archive"), [filename]),
            ],
        ):
            return

        self.dash_model.run_heavy_operation(
            title,
            tr("Exporting catalogue…"),
            partial(
                catalogue_transfer.export_catalogue, self.dash_model.snap_catalogue, Path(filename)
            ),
            show_result_message=True,
            update_dashboard=False,
            error_msg_title=tr("Export error"),
        )

    def __execute_export(
        self,
        snap: Snapshot,
        file_dialog_text: str,
        export_method: Callable[[str, Path], object],
        action_type: ActionType,
        log_prefix: str,
        source: ConfirmationSection,
        op_title: str,
        op_desc: str,
    ):
        """Select the output directory and schedule the chosen export."""
        logger.debug(f"{log_prefix} requested for {snap.name}")
        try:
            directory = QFileDialog.getExistingDirectory(None, file_dialog_text, app.path.__str__())
            if not directory:
                return
            if not confirm_operation(
                self.view,
                op_title,
                tr("You are about to export a ZIP for “{name}”.", name=snap.name),
                tr("Export"),
                [source, ConfirmationSection(tr("Destination folder"), [directory])],
            ):
                return
            self.dash_model.run_heavy_operation(
                op_title,
                op_desc,
                partial(
                    catalogue_transfer.export_snapshot_content,
                    snap,
                    directory,
                    export_method,
                    action_type=action_type,
                    log_prefix=log_prefix,
                ),
                success_msg_title="",
                success_msg="",
                update_dashboard=False,
            )
        except Exception as e:
            UiUtils.show_message(
                tr("Export error"), tr("An error occurred during export: {error}", error=str(e))
            )

    def create_manual_backup(
        self,
        snap: Snapshot,
        backup_type: BackupType,
        on_created: Callable[[object], None] | None = None,
    ):
        """Map live folders when needed, then create the selected manual backup."""
        if backup_type == BackupType.ASSOCIATED_DIRECTORIES:
            ensure_client_paths(
                self.dash_model,
                self.view,
                snap,
                lambda mapping: self.__create_manual_backup(snap, backup_type, on_created, mapping),
            )
        else:
            self.__create_manual_backup(snap, backup_type, on_created, None)

    def __create_manual_backup(
        self,
        snap: Snapshot,
        backup_type: BackupType,
        on_created: Callable[[object], None] | None,
        local_paths: dict[str, Path] | None,
    ):
        """Create the selected manual backup in the configured backup folder."""
        catalogue = self.dash_model.snap_catalogue
        backup_path = catalogue.settings.backup_path
        if backup_path is None:
            MessageBox(
                tr("Backup error"), tr("The backup folder is not configured."), parent=self.view
            ).exec_()
            return
        local = backup_type == BackupType.ASSOCIATED_DIRECTORIES
        description = (
            tr("Back up the current contents of the local folders for {name}.", name=snap.name)
            if local
            else tr("Back up the stored copy of {name}.", name=snap.name)
        )
        if not confirm_operation(
            self.view,
            tr("Create backup"),
            description,
            tr("Create backup"),
            [
                ConfirmationSection(
                    tr("Local folders") if local else tr("Stored snapshot"),
                    [local_paths[item.folder_id] for item in snap.directories]
                    if local and local_paths is not None
                    else [catalogue.path_catalogue / snap.folder_name],
                ),
                ConfirmationSection(tr("Backup folder"), [backup_path]),
            ],
        ):
            return
        self.dash_model.run_heavy_operation(
            tr("Create backup"),
            tr("Creating backup..."),
            with_script_event(
                self.scripts,
                catalogue,
                ScriptEvent(Trigger.BACKUP_CREATED, catalogue.path_catalogue, snap.id, snap.name),
                partial(
                    catalogue_commands.create_manual_backup,
                    catalogue,
                    snap,
                    backup_type,
                    expected_backup_path=backup_path,
                    retained_tree_locks=self.retained_tree_locks,
                ),
            ),
            on_result=on_created,
            success_msg_title=tr("Backup created"),
            success_msg=tr("The backup has been created successfully."),
            error_msg_title=tr("Backup error"),
        )

    def __export_snapshot(self, snap: Snapshot):
        self.__execute_export(
            snap,
            file_dialog_text=tr("Select the save folder for the snapshot"),
            export_method=self.dash_model.snap_catalogue.export_snapshot,
            action_type=ActionType.CATALOGUE_SNAPSHOT_EXPORTED,
            log_prefix="Export",
            source=ConfirmationSection(
                tr("Stored snapshot"),
                [self.dash_model.snap_catalogue.path_catalogue / snap.folder_name],
            ),
            op_title=tr("Export snapshot"),
            op_desc=tr("Exporting snapshot"),
        )

    def __export_snapshot_folders(self, snap: Snapshot):
        catalogue = self.dash_model.snap_catalogue
        sources = {
            tr("Captured copies in the snapshot"): catalogue.export_captured_assoc_dirs,
            tr("Current files in the local folders"): catalogue.export_assoc_dirs,
        }
        source = choose_item(
            self.view, tr("Choose the source of the exported files"), list(sources)
        )
        if source is None:
            return

        def export(mapping: dict[str, Path] | None = None):
            paths = (
                [mapping[item.folder_id] for item in snap.directories]
                if mapping is not None
                else self.__local_paths(snap)
            )
            self.__execute_export(
                snap,
                file_dialog_text=tr("Select the save folder for the associated folders"),
                export_method=sources[source],
                action_type=ActionType.CATALOGUE_ASSOCIATED_FOLDERS_EXPORTED,
                log_prefix=source,
                source=ConfirmationSection(source, paths),
                op_title=tr("Export associated folders"),
                op_desc=tr("Exporting folders"),
            )

        if source == tr("Current files in the local folders"):
            ensure_client_paths(self.dash_model, self.view, snap, export)
        else:
            export()

    def __delete_snap_installed_dirs(self, snap: Snapshot):
        """Confirm and remove the local folders at the selected snapshot's associated paths."""
        logger.debug(f"Installed folders deletion requested for {snap.name}")
        catalogue = self.dash_model.snap_catalogue
        catalogue_path = catalogue.path_catalogue

        def confirm(paths: list[Path] | None):
            if paths is None:
                UiUtils.show_message(
                    tr("Delete installed folders"),
                    tr(
                        "Snappy has no confirmed installation record for this snapshot "
                        "on this computer. Install it once before removing installed folders."
                    ),
                    self.view,
                )
                return
            if not paths:
                UiUtils.show_message(
                    tr("Delete installed folders"),
                    tr("No associated folders exist on this computer."),
                    self.view,
                )
                return
            backup_path = catalogue.settings.backup_path
            if backup_path is None:
                UiUtils.show_message(
                    tr("Backup error"), tr("The backup folder is not configured."), self.view
                )
                return
            if not confirm_operation(
                self.view,
                tr("Delete installed folders"),
                tr("You are about to remove the local folders for “{name}”.", name=snap.name),
                tr("Delete"),
                [
                    ConfirmationSection(
                        tr("Backup"),
                        [backup_path],
                        tr("The folders will be backed up here before deletion."),
                    ),
                    ConfirmationSection(tr("Local folders to delete"), paths),
                ],
            ):
                return
            confirmed_paths = frozenset(paths)

            self.dash_model.run_heavy_operation(
                tr("Delete installed folders"),
                tr("Deleting folders"),
                partial(
                    catalogue_commands.remove_installed_folders,
                    catalogue,
                    snap,
                    expected_catalogue_path=catalogue_path,
                    expected_paths=confirmed_paths,
                ),
                error_msg_title=tr("Deletion error"),
            )

        self.dash_model.run_heavy_operation(
            tr("Delete installed folders"),
            tr("Checking associated folders..."),
            lambda: get_associated_folders_to_delete(catalogue, snap.id),
            on_result=confirm,
            update_dashboard=False,
            error_msg_title=tr("Deletion error"),
        )

    def __update_assoc_dirs_from_installed(self, snap: Snapshot):
        """Show the impact of copying live files into the snapshot before updating it."""
        logger.debug(f"Associated folders update requested for {snap.name}")
        catalogue = self.dash_model.snap_catalogue
        ensure_client_paths(
            self.dash_model,
            self.view,
            snap,
            lambda _paths: self.__prepare_assoc_update(snap, catalogue),
        )

    def __prepare_assoc_update(self, snap: Snapshot, catalogue):

        def confirm(plan: "SnapshotSyncPlan"):
            description = tr(
                "You are about to update “{name}” using the current local files.", name=snap.name
            )
            backup_before_update = app_settings.get(AppSettings.backup_before_update)
            sections = [
                self.__automatic_backup_section(
                    catalogue.settings.bck_before_modify_enabled or backup_before_update
                ),
                self.__pre_update_local_backup_section(catalogue, backup_before_update),
                ConfirmationSection(
                    tr("Stored snapshot"), [catalogue.path_catalogue / snap.folder_name]
                ),
            ]
            if plan.emptying_paths:
                description += " " + tr("Some stored copies will lose all their files.")
                sections.append(
                    ConfirmationSection(
                        tr("Local sources that will empty stored copies"), plan.emptying_paths
                    )
                )
            remaining = [path for path in plan.paths if path not in plan.emptying_paths]
            if remaining:
                sections.append(ConfirmationSection(tr("Folders to capture"), remaining))
            if not confirm_operation(
                self.view,
                tr("Update associated folders"),
                description,
                tr("Update anyway") if plan.emptying_paths else tr("Update"),
                sections,
            ):
                return

            self.dash_model.run_heavy_operation(
                tr("Update associated folders"),
                tr("Updating folders"),
                with_script_event(
                    self.scripts,
                    catalogue,
                    ScriptEvent(
                        Trigger.LOCAL_FOLDERS_UPDATED, catalogue.path_catalogue, snap.id, snap.name
                    ),
                    partial(
                        catalogue_commands.sync_snapshot,
                        catalogue,
                        snap,
                        plan,
                        backup_before_update=backup_before_update,
                        retained_tree_locks=self.retained_tree_locks,
                    ),
                ),
                error_msg_title=tr("Update error"),
            )

        self.dash_model.run_heavy_operation(
            tr("Update associated folders"),
            tr("Checking associated folders..."),
            lambda: catalogue.get_sync_plan(
                snap.id,
                additional_excluded_source_entries=self.__retained_tree_exclusion_entries(),
            ),
            on_result=confirm,
            update_dashboard=False,
            error_msg_title=tr("Update error"),
        )

    def __retained_tree_exclusion_entries(self) -> tuple[tuple[Path, int, int], ...]:
        """Return current retained Snappy entries for the selected catalogue sources."""
        if self.retained_tree_locks is None:
            return ()
        return retained_tree_exclusion_entries(self.retained_tree_locks)

    def __open_catalogue_directory(self):
        """
        Opens the main catalogue directory in the system's file explorer.
        """
        path = app_settings.get(AppSettings.catalogue_path)
        self.__open_directory(Path(path))

    def __open_directory(self, path: Path):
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
            self.__open_directory(path)

        ensure_client_paths(self.dash_model, self.view, snap, open_mapped)
