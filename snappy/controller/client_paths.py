"""Coordinate client-local folder mappings before snapshot operations."""

from collections.abc import Callable
from pathlib import Path

from pylizlib.core.os.snap import Snapshot

from snappy.application.i18n import tr
from snappy.model.dashboard import DashboardModel
from snappy.view.client_paths_dialog import ClientPathsDialog


def ensure_client_paths(
    dashboard: DashboardModel,
    parent,
    snapshot: Snapshot,
    callback: Callable[[dict[str, Path]], None],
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
        if all(association.folder_id in paths for association in snapshot.directories):
            callback(paths)
            return

        dialog = ClientPathsDialog(snapshot, paths, parent)
        if not dialog.exec():
            return
        selected = dialog.paths
        dashboard.run_heavy_operation(
            tr("Save local folder mapping"),
            tr("Saving this computer's folder mapping…"),
            lambda: catalogue.set_client_paths(snapshot.id, selected),
            on_result=lambda _result: callback(selected),
            update_dashboard=False,
            error_msg_title=tr("Folder mapping error"),
            error_msg_template=tr("The folder mapping could not be saved: {error}"),
        )

    dashboard.run_heavy_operation(
        tr("Check local folder mapping"),
        tr("Checking folders for this computer…"),
        lambda: catalogue.get_client_paths(snapshot.id),
        on_result=loaded,
        update_dashboard=False,
        error_msg_title=tr("Folder mapping error"),
        error_msg_template=tr("The local folder mapping could not be loaded: {error}"),
    )
