from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qtfw.util.ui import UiUtils
from PySide6.QtWidgets import QFileDialog

from snappy.application.app import app
from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.core.snap import Snapshot
from snappy.model.catalogue import transfers as catalogue_transfer
from snappy.model.history import ActionType
from snappy.view.common.dialogs import choose_item
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController


@dataclass
class TransfersController:
    catalogue: "CatalogueController"

    def import_zip(self, single_snapshot: bool):
        """Import the selected archive with the chosen catalogue workflow."""
        filename, _ = QFileDialog.getOpenFileName(
            self.catalogue.view,
            tr("Select a ZIP archive"),
            str(app.path),
            tr("ZIP archives (*.zip)"),
        )
        if not filename:
            return
        archive = Path(filename)
        catalogue = self.catalogue.dash_model.snap_catalogue

        description = (
            tr("Import one snapshot. Its ID must be new to the catalogue.")
            if single_snapshot
            else tr("Import snapshots from this archive. Existing snapshot IDs will be skipped.")
        )
        if not self.catalogue.confirm(
            self.catalogue.view,
            tr("Import ZIP"),
            description,
            tr("Import"),
            [
                ConfirmationSection(tr("Source archive"), [archive]),
                ConfirmationSection(tr("Catalogue destination"), [catalogue.path_catalogue]),
            ],
        ):
            return

        self.catalogue.dash_model.run_heavy_operation(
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

    def export_catalogue(self):
        title = tr("Export catalogue")
        filename, _ = QFileDialog.getSaveFileName(
            self.catalogue.view,
            title,
            str(Path(app.path) / "catalogue_export.zip"),
            tr("ZIP archives (*.zip)"),
        )
        if not filename:
            return

        catalogue = self.catalogue.dash_model.snap_catalogue
        if not self.catalogue.confirm(
            self.catalogue.view,
            title,
            tr("Write a ZIP containing the snapshots stored in the catalogue."),
            tr("Export"),
            [
                ConfirmationSection(tr("Source catalogue"), [catalogue.path_catalogue]),
                ConfirmationSection(tr("Destination archive"), [filename]),
            ],
        ):
            return

        self.catalogue.dash_model.run_heavy_operation(
            title,
            tr("Exporting catalogue…"),
            partial(
                catalogue_transfer.export_catalogue,
                self.catalogue.dash_model.snap_catalogue,
                Path(filename),
            ),
            show_result_message=True,
            update_dashboard=False,
            error_msg_title=tr("Export error"),
        )

    def _execute_export(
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
            if not self.catalogue.confirm(
                self.catalogue.view,
                op_title,
                tr("You are about to export a ZIP for “{name}”.", name=snap.name),
                tr("Export"),
                [source, ConfirmationSection(tr("Destination folder"), [directory])],
            ):
                return
            self.catalogue.dash_model.run_heavy_operation(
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

    def export_snapshot(self, snap: Snapshot):
        self._execute_export(
            snap,
            file_dialog_text=tr("Select the save folder for the snapshot"),
            export_method=self.catalogue.dash_model.snap_catalogue.export_snapshot,
            action_type=ActionType.CATALOGUE_SNAPSHOT_EXPORTED,
            log_prefix="Export",
            source=ConfirmationSection(
                tr("Stored snapshot"),
                [self.catalogue.dash_model.snap_catalogue.path_catalogue / snap.folder_name],
            ),
            op_title=tr("Export snapshot"),
            op_desc=tr("Exporting snapshot"),
        )

    def export_snapshot_folders(self, snap: Snapshot):
        catalogue = self.catalogue.dash_model.snap_catalogue
        sources = {
            tr("Captured copies in the snapshot"): catalogue.export_captured_assoc_dirs,
            tr("Current files in the local folders"): catalogue.export_assoc_dirs,
        }
        source = choose_item(
            self.catalogue.view, tr("Choose the source of the exported files"), list(sources)
        )
        if source is None:
            return

        def export(mapping: dict[str, Path] | None = None):
            paths = (
                [mapping[item.folder_id] for item in snap.directories]
                if mapping is not None
                else self.catalogue.local_paths(snap)
            )
            self._execute_export(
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
            ensure_client_paths(self.catalogue.dash_model, self.catalogue.view, snap, export)
        else:
            export()
