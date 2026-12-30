from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qtfw.util.ui import UiUtils

from snappy.application.i18n import tr
from snappy.core.snap import Snapshot
from snappy.core.snap.operations.removal.plan import RemovalPaths
from snappy.model.catalogue import commands as catalogue_commands
from snappy.model.catalogue.associations import (
    get_associated_folders_to_delete,
)
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController


@dataclass
class AssociationsController:
    catalogue: "CatalogueController"

    def delete_snap_installed_dirs(self, snap: Snapshot):
        """Confirm and remove the local folders at the selected snapshot's associated paths."""
        logger.debug(f"Installed folders deletion requested for {snap.name}")
        catalogue = self.catalogue.dash_model.snap_catalogue
        catalogue_path = catalogue.path_catalogue

        def confirm(paths: list[Path] | None):
            if paths is None:
                UiUtils.show_message(
                    tr("Delete installed folders"),
                    tr(
                        "Snappy has no confirmed installation record for this snapshot "
                        "on this computer. Install it once before removing installed folders."
                    ),
                    self.catalogue.view,
                )
                return
            if not paths:
                UiUtils.show_message(
                    tr("Delete installed folders"),
                    tr("No associated folders exist on this computer."),
                    self.catalogue.view,
                )
                return
            backup_path = catalogue.settings.backup_path
            if backup_path is None:
                UiUtils.show_message(
                    tr("Backup error"),
                    tr("The backup folder is not configured."),
                    self.catalogue.view,
                )
                return
            if not self.catalogue.confirm(
                self.catalogue.view,
                tr("Delete installed folders"),
                tr("You are about to remove the local folders for “{name}”.", name=snap.name),
                tr("Delete"),
                [
                    ConfirmationSection(
                        tr("Backup"),
                        [backup_path],
                        tr("The folders will be backed up here before deletion."),
                    ),
                    ConfirmationSection(
                        tr("Local folders to delete"),
                        paths,
                        tr(
                            "Verify the backup and keep the original folders in hidden "
                            "recovery folders nearby."
                        ),
                    ),
                ],
            ):
                return
            confirmed_paths = paths if isinstance(paths, RemovalPaths) else frozenset(paths)

            self.catalogue.dash_model.run_heavy_operation(
                tr("Delete installed folders"),
                tr("Deleting folders"),
                partial(
                    catalogue_commands.remove_installed_folders,
                    catalogue,
                    snap,
                    expected_catalogue_path=catalogue_path,
                    expected_paths=confirmed_paths,
                    script_history=self.catalogue.script_history,
                ),
                error_msg_title=tr("Deletion error"),
            )

        self.catalogue.dash_model.run_heavy_operation(
            tr("Delete installed folders"),
            tr("Checking associated folders..."),
            lambda: get_associated_folders_to_delete(catalogue, snap.id),
            on_result=confirm,
            update_dashboard=False,
            error_msg_title=tr("Deletion error"),
        )
