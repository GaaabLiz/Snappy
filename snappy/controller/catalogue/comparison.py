from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from PySide6.QtCore import Qt
from qfluentwidgets import InfoBar, InfoBarPosition

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.core.history import ActionCategory, ActionType
from snappy.core.scripts.domain import EventType as Trigger
from snappy.core.scripts.recovery.tree_versions import (
    retained_tree_exclusion_entries,
)
from snappy.core.snap import Snapshot
from snappy.model.catalogue import commands as catalogue_commands
from snappy.model.history import log_action
from snappy.model.scripts.events import (
    CatalogueEventRequest as ScriptEvent,
)
from snappy.model.scripts.events import (
    with_catalogue_event as with_script_event,
)
from snappy.view.catalogue.comparison.dialog import SnapshotComparisonDialog
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController
    from snappy.core.snap import SnapshotComparisonReport, SnapshotModifiedFile
    from snappy.core.snap.operations.sync import SnapshotSyncPlan


@dataclass
class ComparisonController:
    catalogue: "CatalogueController"

    def _pre_update_local_backup_section(self, catalogue, enabled: bool) -> ConfirmationSection:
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

    def review_local_changes(self, snap: Snapshot):
        catalogue = self.catalogue.dash_model.snap_catalogue
        ensure_client_paths(
            self.catalogue.dash_model,
            self.catalogue.view,
            snap,
            lambda _paths: self._compare_local_changes(snap, catalogue),
        )

    def _compare_local_changes(self, snap: Snapshot, catalogue):

        def compare() -> tuple["SnapshotComparisonReport", Path]:
            report = catalogue.compare_snapshot_with_local(snap.id, include_text_previews=False)
            snapshot_path = catalogue.get_snap_directory_path(snap)
            if snapshot_path is None:
                raise FileNotFoundError(tr("This snapshot is no longer in the catalogue."))
            return report, snapshot_path

        def show_review(result: tuple["SnapshotComparisonReport", Path]):
            report, snapshot_path = result
            dialog = SnapshotComparisonDialog(
                report, self.catalogue.view, snapshot_path=snapshot_path
            )

            def open_file(folder_id: str, entry: "SnapshotModifiedFile"):
                dialog.set_file_diff_loading(True)
                started = self.catalogue.dash_model.run_heavy_operation(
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
            completed = self.catalogue.dash_model.signal_on_update_complete
            completed.connect(dialog.finish_file_diff)
            try:
                update_requested = dialog.exec()
            finally:
                completed.disconnect(dialog.finish_file_diff)
            if update_requested:
                self._update_assoc_dirs_from_installed(snap)

        self.catalogue.dash_model.run_heavy_operation(
            tr("Update / Compare"),
            tr("Comparing captured and local files…"),
            compare,
            on_result=show_review,
            update_dashboard=False,
            error_msg_title=tr("Comparison error"),
        )

    def verify_snapshot_integrity(self, snap: Snapshot):
        """Verify a snapshot on a worker and report success or failure to the user."""
        catalogue = self.catalogue.dash_model.snap_catalogue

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
                parent=self.catalogue.view,
            )

        self.catalogue.dash_model.run_heavy_operation(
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

    def _update_assoc_dirs_from_installed(self, snap: Snapshot):
        """Show the impact of copying live files into the snapshot before updating it."""
        logger.debug(f"Associated folders update requested for {snap.name}")
        catalogue = self.catalogue.dash_model.snap_catalogue
        ensure_client_paths(
            self.catalogue.dash_model,
            self.catalogue.view,
            snap,
            lambda _paths: self._prepare_assoc_update(snap, catalogue),
        )

    def _prepare_assoc_update(self, snap: Snapshot, catalogue):

        def confirm(plan: "SnapshotSyncPlan"):
            description = tr(
                "You are about to update “{name}” using the current local files.", name=snap.name
            )
            backup_before_update = app_settings.get(AppSettings.backup_before_update)
            sections = [
                self.catalogue.automatic_backup_section(
                    catalogue.settings.bck_before_modify_enabled or backup_before_update
                ),
                self._pre_update_local_backup_section(catalogue, backup_before_update),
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
            if not self.catalogue.confirm(
                self.catalogue.view,
                tr("Update associated folders"),
                description,
                tr("Update anyway") if plan.emptying_paths else tr("Update"),
                sections,
            ):
                return

            self.catalogue.dash_model.run_heavy_operation(
                tr("Update associated folders"),
                tr("Updating folders"),
                with_script_event(
                    self.catalogue.scripts,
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
                        retained_tree_locks=self.catalogue.retained_tree_locks,
                    ),
                ),
                error_msg_title=tr("Update error"),
            )

        self.catalogue.dash_model.run_heavy_operation(
            tr("Update associated folders"),
            tr("Checking associated folders..."),
            lambda: catalogue.get_sync_plan(
                snap.id,
                additional_excluded_source_entries=self._retained_tree_exclusion_entries(),
            ),
            on_result=confirm,
            update_dashboard=False,
            error_msg_title=tr("Update error"),
        )

    def _retained_tree_exclusion_entries(self) -> tuple[tuple[Path, int, int], ...]:
        """Return current retained Snappy entries for the selected catalogue sources."""
        if self.catalogue.retained_tree_locks is None:
            return ()
        return retained_tree_exclusion_entries(self.catalogue.retained_tree_locks)
