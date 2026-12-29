from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from qfluentwidgets import MessageBox

from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.core.scripts.domain import EventType as Trigger
from snappy.core.snap import BackupType, Snapshot
from snappy.model.catalogue import commands as catalogue_commands
from snappy.model.scripts.events import (
    CatalogueEventRequest as ScriptEvent,
)
from snappy.model.scripts.events import (
    with_catalogue_event as with_script_event,
)
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController


@dataclass
class BackupsController:
    catalogue: "CatalogueController"

    def create_manual_backup(
        self,
        snap: Snapshot,
        backup_type: BackupType,
        on_created: Callable[[object], None] | None = None,
    ):
        """Map live folders when needed, then create the selected manual backup."""
        if backup_type == BackupType.ASSOCIATED_DIRECTORIES:
            ensure_client_paths(
                self.catalogue.dash_model,
                self.catalogue.view,
                snap,
                lambda mapping: self._create_manual_backup(snap, backup_type, on_created, mapping),
            )
        else:
            self._create_manual_backup(snap, backup_type, on_created, None)

    def _create_manual_backup(
        self,
        snap: Snapshot,
        backup_type: BackupType,
        on_created: Callable[[object], None] | None,
        local_paths: dict[str, Path] | None,
    ):
        """Create the selected manual backup in the configured backup folder."""
        catalogue = self.catalogue.dash_model.snap_catalogue
        backup_path = catalogue.settings.backup_path
        if backup_path is None:
            MessageBox(
                tr("Backup error"),
                tr("The backup folder is not configured."),
                parent=self.catalogue.view,
            ).exec_()
            return
        local = backup_type == BackupType.ASSOCIATED_DIRECTORIES
        description = (
            tr("Back up the current contents of the local folders for {name}.", name=snap.name)
            if local
            else tr("Back up the stored copy of {name}.", name=snap.name)
        )
        if not self.catalogue.confirm(
            self.catalogue.view,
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
        self.catalogue.dash_model.run_heavy_operation(
            tr("Create backup"),
            tr("Creating backup..."),
            with_script_event(
                self.catalogue.scripts,
                catalogue,
                ScriptEvent(Trigger.BACKUP_CREATED, catalogue.path_catalogue, snap.id, snap.name),
                partial(
                    catalogue_commands.create_manual_backup,
                    catalogue,
                    snap,
                    backup_type,
                    expected_backup_path=backup_path,
                    retained_tree_locks=self.catalogue.retained_tree_locks,
                ),
            ),
            on_result=on_created,
            success_msg_title=tr("Backup created"),
            success_msg=tr("The backup has been created successfully."),
            error_msg_title=tr("Backup error"),
        )
