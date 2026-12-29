"""Coordinate client-local folder mappings before snapshot operations."""

from collections.abc import Callable
from pathlib import Path

from snappy.application.i18n import tr
from snappy.core.history import ActionCategory, ActionType
from snappy.core.snap import Snapshot
from snappy.model.dashboard import DashboardModel
from snappy.model.history import log_action
from snappy.view.catalogue.associations.paths import ClientPathsDialog


def ensure_client_paths(
    dashboard: DashboardModel,
    parent,
    snapshot: Snapshot,
    callback: Callable[[dict[str, Path]], None],
    *,
    on_incomplete=None,
    is_active=lambda: True,
) -> None:
    """Load or collect the complete per-profile path mapping on catalogue workers."""
    catalogue = dashboard.snap_catalogue
    if catalogue.settings.client_state_directory is None:
        callback(
            {
                association.folder_id: Path(association.original_path)
                for association in snapshot.directories
            }
        )
        return

    def loaded(paths: dict[str, Path]):
        if not is_active():
            if on_incomplete:
                on_incomplete(None)
            return
        if all(association.folder_id in paths for association in snapshot.directories):
            callback(paths)
            return

        dialog = ClientPathsDialog(snapshot, paths, parent)
        if not dialog.exec() or not is_active():
            if on_incomplete:
                on_incomplete(None)
            return
        selected = dialog.paths

        def save_mapping():
            catalogue.set_client_paths(snapshot.id, selected)

        def mapping_saved(_result):
            log_action(
                ActionCategory.CATALOGUE,
                ActionType.CATALOGUE_LOCAL_FOLDER_MAPPING_SAVED,
                f"{snapshot.name}; folders={len(selected)}",
            )
            callback(selected)

        dashboard.run_heavy_operation(
            tr("Save local folder mapping"),
            tr("Saving this computer's folder mapping…"),
            save_mapping,
            on_result=mapping_saved,
            on_incomplete=on_incomplete,
            is_cancelled=(lambda: not is_active()) if on_incomplete else None,
            update_dashboard=False,
            error_msg_title=tr("Folder mapping error"),
            error_msg_template=tr("The folder mapping could not be saved: {error}"),
        )

    dashboard.run_heavy_operation(
        tr("Check local folder mapping"),
        tr("Checking folders for this computer…"),
        lambda: catalogue.get_client_paths(snapshot.id),
        on_result=loaded,
        on_incomplete=on_incomplete,
        is_cancelled=(lambda: not is_active()) if on_incomplete else None,
        update_dashboard=False,
        error_msg_title=tr("Folder mapping error"),
        error_msg_template=tr("The local folder mapping could not be loaded: {error}"),
    )
