"""Bind catalogue services to the current application profile."""

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.catalogue.associations import FolderAssociations

_service = FolderAssociations(
    tr=lambda *args, **kwargs: tr(*args, **kwargs),
    clear_destination=lambda: app_settings.get(
        AppSettings.clear_snap_attached_folders_before_install
    ),
    verify_backup=lambda: app_settings.get(AppSettings.verify_backup_before_removal),
)
get_installation_plan = _service.get_installation_plan
install_confirmed_snapshot = _service.install_confirmed_snapshot
get_associated_folders_to_delete = _service.get_associated_folders_to_delete
delete_associated_folders = _service.delete_associated_folders
