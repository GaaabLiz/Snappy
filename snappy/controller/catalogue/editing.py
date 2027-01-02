import platform
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qtfw.util.ui import UiUtils

from snappy.application.i18n import tr
from snappy.controller.client_paths import ensure_client_paths
from snappy.core.catalogue import DuplicateMode
from snappy.core.catalogue.custom_fields import merge_custom_data
from snappy.core.scripts.domain import EventType as Trigger
from snappy.core.snap import Snapshot
from snappy.model.catalogue import commands as catalogue_commands
from snappy.model.catalogue.forms import SnapshotFormData
from snappy.model.scripts.events import (
    CatalogueEventRequest as ScriptEvent,
)
from snappy.model.scripts.events import (
    with_catalogue_event as with_script_event,
)
from snappy.view.catalogue.editing.dialog import DialogConfig
from snappy.view.util.confirmation import ConfirmationSection

if TYPE_CHECKING:
    from snappy.controller.catalogue import CatalogueController


@dataclass
class EditingController:
    catalogue: "CatalogueController"

    def open_config_dialog(self, edit_mode: bool, snap: Snapshot | None = None):
        """
        Opens a dialog for creating or editing a snapshot configuration.

        Args:
            edit_mode (bool): True if editing an existing snapshot, False if creating a new one.
            snap (Snapshot | None): The snapshot to edit if edit_mode is True, otherwise None.
        """
        self._open_config_dialog_with_paths(edit_mode, snap, None)

    def _open_config_dialog_with_paths(
        self,
        edit_mode: bool,
        snap: Snapshot | None,
        client_paths: dict[str, Path] | None,
    ):
        dialog_snapshot = snap
        if snap is not None and client_paths is not None:
            dialog_snapshot = snap.clone()
            if self.catalogue.dash_model.snap_catalogue.settings.client_state_directory is not None:
                dialog_snapshot.os_created = platform.system()
            for association in dialog_snapshot.directories:
                if association.folder_id in client_paths:
                    association.original_path = str(client_paths[association.folder_id])
        dialog = DialogConfig(
            self.catalogue.dash_model.cached_data,
            edit_mode,
            dialog_snapshot,
            catalogue_path=self.catalogue.dash_model.snap_catalogue.path_catalogue,
        )
        try:
            if not dialog.exec():
                return
            form = dialog.output_data
            if form is None:
                return
            catalogue = self.catalogue.dash_model.snap_catalogue
            destination = catalogue.path_catalogue / form["id"]
            sections = []
            if edit_mode:
                if snap is None:
                    return
                op_name = tr("Modify configuration")
                op_desc = tr("Modifying configuration")
                sections.append(ConfirmationSection(tr("Stored snapshot"), [destination]))
                removed = []
                if form["directories_changed"]:
                    original_paths = (
                        [str(client_paths[item.folder_id]) for item in snap.directories]
                        if client_paths is not None
                        else self.catalogue.local_paths(snap)
                    )
                    folder_ids = form.get("folder_ids")
                    if folder_ids is None:
                        by_path = dict(zip(original_paths, (i.folder_id for i in snap.directories)))
                        folder_ids = tuple(by_path.get(path) for path in form["directories"])
                        form = form.copy()
                        form["folder_ids"] = folder_ids
                    removed = [
                        path
                        for item, path in zip(snap.directories, original_paths, strict=True)
                        if item.folder_id not in folder_ids
                    ]
                    added = [
                        path
                        for path, key in zip(form["directories"], folder_ids, strict=True)
                        if key is None
                    ]
                    if removed:
                        sections.append(ConfirmationSection(tr("Stored copies to remove"), removed))
                    if added:
                        sections.append(ConfirmationSection(tr("Folders to capture"), added))
                if removed:
                    backup_path = (
                        catalogue.settings.backup_path
                        or catalogue.path_catalogue / ".snappy-edit-backups"
                    )
                    backup_section = ConfirmationSection(tr("Backup"), [backup_path])
                else:
                    backup_section = self.catalogue.automatic_backup_section(
                        catalogue.settings.bck_before_modify_enabled
                    )
                sections.insert(0, backup_section)
                description = tr("You are about to save changes to “{name}”.", name=snap.name)
                button = tr("Save")

                def action():
                    catalogue_commands.edit_snapshot(
                        catalogue,
                        snap,
                        form,
                        retained_tree_locks=self.catalogue.retained_tree_locks,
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
                        catalogue, form, retained_tree_locks=self.catalogue.retained_tree_locks
                    )

                success_title = tr("Snapshot created")
                success_message = tr("The snapshot has been created successfully.")

            if not self.catalogue.confirm(
                self.catalogue.view, op_name, description, button, sections
            ):
                return

            self.catalogue.dash_model.run_heavy_operation(
                op_name,
                op_desc,
                with_script_event(
                    self.catalogue.scripts,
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

    def edit_snapshot(self, snap: Snapshot):
        """
        Initiates the process to edit an existing snapshot configuration.

        Args:
            snap (Snapshot): The snapshot to edit.
        """

        def open_editor(paths: dict[str, Path]):
            try:
                self._open_config_dialog_with_paths(True, snap, paths)
            except Exception as error:
                UiUtils.show_message(
                    tr("Edit error"),
                    tr("An error occurred during editing: {error}", error=str(error)),
                )

        try:
            ensure_client_paths(self.catalogue.dash_model, self.catalogue.view, snap, open_editor)
        except Exception as error:
            UiUtils.show_message(
                tr("Edit error"),
                tr("An error occurred during editing: {error}", error=str(error)),
            )

    def delete_snapshot(self, snap: Snapshot):
        """
        Prompts the user to confirm, then deletes the specified snapshot.

        Args:
            snap (Snapshot): The snapshot to delete.
        """
        logger.debug(f"Deletion requested for {snap.name}")
        try:
            catalogue = self.catalogue.dash_model.snap_catalogue
            sections = [
                self.catalogue.automatic_backup_section(
                    catalogue.settings.bck_before_delete_enabled
                ),
                ConfirmationSection(
                    tr("Stored snapshot to delete"),
                    [catalogue.path_catalogue / snap.folder_name],
                ),
            ]
            if local_sources := self.catalogue.local_paths(snap):
                sections.append(
                    ConfirmationSection(
                        tr("Captured copies to delete"),
                        local_sources,
                        tr("These are the original paths of the copies stored in the snapshot."),
                    )
                )
            if not self.catalogue.confirm(
                self.catalogue.view,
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

            self.catalogue.dash_model.run_heavy_operation(
                tr("Delete configuration"),
                tr("Deleting configuration"),
                with_script_event(
                    self.catalogue.scripts,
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

    def _edit_duplicate_form(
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
            self.catalogue.dash_model.cached_data,
            False,
            seed,
            parent=self.catalogue.view,
            catalogue_path=self.catalogue.dash_model.snap_catalogue.path_catalogue,
        )
        if not dialog.exec() or dialog.output_data is None:
            return None

        form = dialog.output_data
        custom_data = merge_custom_data(
            draft["custom_data"], form["custom_data"], form.get("custom_data_remove", ())
        )
        return {**form, "custom_data": custom_data}

    def duplicate_snapshot(self, snap: Snapshot, mode: DuplicateMode):
        if mode is DuplicateMode.CAPTURED:
            self._duplicate_snapshot_with_paths(snap, mode, None)
            return
        ensure_client_paths(
            self.catalogue.dash_model,
            self.catalogue.view,
            snap,
            lambda paths: self._duplicate_snapshot_with_paths(snap, mode, paths),
        )

    def _duplicate_snapshot_with_paths(
        self,
        snap: Snapshot,
        mode: DuplicateMode,
        local_paths: dict[str, Path] | None,
    ):
        catalogue = self.catalogue.dash_model.snap_catalogue
        title = tr("Duplicate configuration")
        sections = []
        form = None
        if mode is not DuplicateMode.CAPTURED:
            form = catalogue_commands.local_duplicate_form(catalogue, snap, local_paths=local_paths)
            if mode is DuplicateMode.LOCAL_MANUAL:
                form = self._edit_duplicate_form(snap, form, local_paths)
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
        if not self.catalogue.confirm(
            self.catalogue.view, title, description, tr("Duplicate"), sections
        ):
            return
        self.catalogue.dash_model.run_heavy_operation(
            title,
            tr("Duplicating configuration"),
            with_script_event(
                self.catalogue.scripts,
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
                    retained_tree_locks=self.catalogue.retained_tree_locks,
                ),
            ),
            success_msg_title=tr("Configuration duplicated"),
            success_msg=tr("The configuration has been duplicated successfully."),
            error_msg_title=tr("Duplication error"),
        )
