"""Keep snapshot settings, catalogue paths and dashboard notifications in sync."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from PySide6.QtCore import QIODevice, QObject, QSaveFile, Signal

from snappy.application.app import AppSettings, app_settings, snap_settings
from snappy.application.i18n import tr
from snappy.domain.custom_fields import CustomField, encode_custom_fields
from snappy.model import backup_commands
from snappy.model.history import ActionCategory, ActionType, log_action

if TYPE_CHECKING:
    from pylizlib.core.os.snap import SnapshotCatalogue
    from pylizlib.core.os.snap.domain import SnapshotBackupCleanupPlan


def _restore_catalogue_paths(
    catalogue: SnapshotCatalogue, backend_path: Path, configured_path: str
) -> None:
    """Restore the library path and retry saving the previous setting if it changed."""
    catalogue.path_catalogue = backend_path
    try:
        if app_settings.get(AppSettings.catalogue_path) != configured_path:
            app_settings.set(AppSettings.catalogue_path, configured_path)
    except Exception as rollback_error:
        logger.error("Unable to restore the configured catalogue path: {}", rollback_error)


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
        settings[option.group][option.name] = encode_custom_fields(fields)
        contents = json.dumps(settings, ensure_ascii=False, indent=4).encode("utf-8")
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
        self.custom_fields_saved.emit()

    def set_catalogue_path(self, directory: str):
        """Save the catalogue path and refresh once the dashboard is released."""
        if self.dash_model.operation_active:
            return False
        catalogue_path = Path(directory)
        if not catalogue_path.is_absolute():
            raise ValueError(tr("Choose an absolute catalogue path."))

        previous_setting_path = app_settings.get(AppSettings.catalogue_path)
        previous_backend_path = getattr(
            self.dash_model.snap_catalogue, "path_catalogue", previous_setting_path
        )
        self.dash_model.operation_active = True
        try:
            logger.info(f"Changing catalogue path to: {directory}")
            self.dash_model.snap_catalogue.set_catalogue_path(catalogue_path)
            app_settings.set(AppSettings.catalogue_path, str(catalogue_path))
            if previous_backend_path != catalogue_path:
                self.dash_model.invalidate_catalogue_data()
            log_action(
                ActionCategory.SETTINGS, ActionType.SETTINGS_CATALOGUE_PATH_CHANGED, directory
            )
            self.catalogue_path_updated.emit(directory)
        except Exception:
            _restore_catalogue_paths(
                self.dash_model.snap_catalogue, previous_backend_path, previous_setting_path
            )
            logger.exception("Failed to change catalogue path; restored the previous path.")
            raise
        finally:
            self.dash_model.operation_active = False

        self.dash_model.update()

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
        Logs that the user confirmed the application restart due to theme/language change.
        """
        logger.info("User confirmed restart for language/theme change")
        log_action(
            ActionCategory.SETTINGS, ActionType.SETTINGS_RESTART_CONFIRMED, "theme/language change"
        )
