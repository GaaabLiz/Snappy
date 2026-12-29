"""Keep snapshot settings, catalogue paths and dashboard notifications in sync."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from PySide6.QtCore import QIODevice, QObject, QSaveFile, Signal

from snappy.application.app import AppSettings, app_settings, snap_settings
from snappy.core.catalogue.configuration import (
    PreparedCatalogueConfiguration,
)
from snappy.core.catalogue.custom_fields import CustomField, encode_custom_fields
from snappy.core.history import ActionCategory, ActionType
from snappy.model.catalogue import backups as backup_commands
from snappy.model.catalogue.configuration import (
    prepare_catalogue_configuration,
    save_catalogue_configuration,
)
from snappy.model.history import log_action

if TYPE_CHECKING:
    from snappy.core.snap.domain import SnapshotBackupCleanupPlan


def _save_backup_path(backup_path: Path) -> None:
    """Save the backup path and restore QConfig's in-memory value on failure."""
    option = AppSettings.backup_path
    previous_path = app_settings.get(option)
    try:
        app_settings.set(option, backup_path)
    except Exception:
        app_settings.set(option, previous_path, save=False)
        raise


class SettingModel(QObject):
    """Apply settings and notify the dashboard and views after a successful change."""

    # Signals
    catalogue_path_updated = Signal(str)
    backup_path_updated = Signal(str)
    settings_synchronized = Signal()
    custom_fields_saved = Signal()

    def __init__(self, dash_model, parent=None):
        """
        Initializes the SettingModel.

        Args:
            dash_model: The dashboard model, required to access the catalogue.
            parent: Optional parent QObject.
        """
        super().__init__(parent)
        self.dash_model = dash_model

        # Connect AppSettings changes to the synchronization method
        AppSettings.backup_before_install.valueChanged.connect(self.sync_snap_settings)
        AppSettings.backup_before_edit.valueChanged.connect(self.sync_snap_settings)
        AppSettings.backup_before_delete.valueChanged.connect(self.sync_snap_settings)

    def save_custom_fields(self, fields: tuple[CustomField, ...]) -> None:
        """Publish the complete settings document before updating the live profile."""
        option = AppSettings.snap_custom_data
        settings = app_settings.toDict()
        group_settings = settings.get(option.group, {})
        previous_fields = (
            option.serializer.deserialize(group_settings.get(option.name, []))
            if isinstance(group_settings, dict)
            else ()
        )
        settings[option.group][option.name] = encode_custom_fields(fields)
        contents = json.dumps(settings, ensure_ascii=False, indent=4).encode("utf-8")
        previous_by_key = {field.key: field for field in previous_fields}
        current_by_key = {field.key: field for field in fields}
        app_settings.file.parent.mkdir(parents=True, exist_ok=True)
        file = QSaveFile(str(app_settings.file))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(file.errorString())
        if file.write(contents) != len(contents):
            error = file.errorString()
            file.cancelWriting()
            raise OSError(error)
        if not file.commit():
            raise OSError(file.errorString())
        app_settings.set(option, fields, save=False)
        if previous_by_key != current_by_key:
            changed_keys = sorted(
                key
                for key in previous_by_key.keys() | current_by_key.keys()
                if previous_by_key.get(key) != current_by_key.get(key)
            )
            log_action(
                ActionCategory.SETTINGS,
                ActionType.SETTINGS_CUSTOM_FIELDS_UPDATED,
                f"fields={', '.join(changed_keys)}",
            )
        self.custom_fields_saved.emit()

    def set_catalogue_path(self, directory: str):
        """Switch to a verified local catalogue, preserving the legacy path API."""
        prepared = prepare_catalogue_configuration(directory, remote=False)
        return self.apply_catalogue_configuration(prepared)

    def apply_catalogue_configuration(self, prepared: PreparedCatalogueConfiguration):
        """Persist and activate a catalogue already verified by the settings worker."""
        if self.dash_model.operation_active:
            return False
        configuration = prepared.configuration
        catalogue_path = configuration.path
        self.dash_model.operation_active = True
        try:
            logger.info("Changing catalogue configuration to: {}", catalogue_path)
            save_catalogue_configuration(configuration)
            snap_settings.client_state_directory = prepared.settings.client_state_directory
            live_catalogue = self.dash_model.snap_catalogue
            previous_backend_path = live_catalogue.path_catalogue
            previous_remote_identity = getattr(live_catalogue, "remote_identity", None)
            live_catalogue.path_catalogue = prepared.catalogue.path_catalogue
            live_catalogue.remote_identity = prepared.catalogue.remote_identity
            live_catalogue.settings = snap_settings
            if (previous_backend_path, previous_remote_identity) != (
                catalogue_path,
                configuration.remote_identity,
            ):
                self.dash_model.invalidate_catalogue_data()
            log_action(
                ActionCategory.SETTINGS,
                ActionType.SETTINGS_CATALOGUE_PATH_CHANGED,
                str(catalogue_path),
            )
            self.catalogue_path_updated.emit(str(catalogue_path))
        except Exception:
            logger.exception("Failed to save the verified catalogue configuration.")
            raise
        finally:
            self.dash_model.operation_active = False

        self.dash_model.update()

    @staticmethod
    def prepare_catalogue_configuration(directory: str, remote: bool):
        """Validate the selected folder and, for an explicit remote setup, provision it."""
        return prepare_catalogue_configuration(directory, remote=remote)

    def set_backup_path(self, directory: str):
        """Save the selected folder before applying it to the live snapshot settings."""
        if self.dash_model.operation_active:
            return False
        backup_path = Path(directory)
        _save_backup_path(backup_path)

        snap_settings.backup_path = backup_path
        logger.info(f"Backup path changed to: {directory}")
        log_action(ActionCategory.SETTINGS, ActionType.SETTINGS_BACKUP_PATH_CHANGED, directory)
        self.backup_path_updated.emit(directory)
        self.dash_model.update()

    def clear_backup_directory(self, plan: SnapshotBackupCleanupPlan) -> int:
        """Apply the cleanup plan confirmed in the settings view."""
        return backup_commands.clear_managed_backups(self.dash_model.snap_catalogue, plan)

    def sync_snap_settings(self, *args, **kwargs):
        """Apply the automatic backup switches to the live library settings."""
        snap_settings.backup_pre_install = app_settings.get(AppSettings.backup_before_install)
        snap_settings.backup_pre_modify = app_settings.get(AppSettings.backup_before_edit)
        snap_settings.backup_pre_delete = app_settings.get(AppSettings.backup_before_delete)
        self.settings_synchronized.emit()

    def log_restart_confirmed(self):
        """
        Logs that the user confirmed an application restart to apply a setting change.
        """
        logger.info("User confirmed restart for settings change")
        log_action(
            ActionCategory.SETTINGS, ActionType.SETTINGS_RESTART_CONFIRMED, "settings change"
        )
