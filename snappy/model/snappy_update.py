import os
from pathlib import Path

from loguru import logger
from pylizlib.core.os.commands import is_software_installed
from pylizlib.core.os.windows.processes import WindowsOsUtils
from pylizlib.qt.handler.operation_core import Task
from pylizlib.qtfw.domain.sw import SoftwareData
from qfluentwidgets import FluentIcon

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.snap import SnapshotCatalogue
from snappy.model.catalogue.tasks import CatalogueTask


class TaskGetMonitoredSoftware(Task):
    """
    Task to retrieve the list of monitored software.

    This task fetches the configured software executables from settings and
    checks their installation status, running state, and version.
    """

    def __init__(self):
        """
        Initializes the TaskGetMonitoredSoftware task.
        """
        super().__init__(tr("Retrieving Monitored Software"))

    def execute(self) -> list[SoftwareData]:
        """
        Executes the task to fetch and process monitored software.

        Returns:
            list[SoftwareData]: A list of SoftwareData objects representing the monitored
            applications.
        """
        logger.debug("Fetching monitored software list...")
        setting_item = getattr(AppSettings, "starred_exes", None)
        if setting_item is None:
            return []

        data_list: list[str] = app_settings.get(setting_item)
        data_objs: list[SoftwareData] = []
        # for i in range(1, 50000000):
        #     progress = int((i / 50000000) * 100)
        # self.update_task_progress(progress)
        for data in data_list:
            obj = SoftwareData(
                path=Path(data),
                is_service=False,
                icon=FluentIcon.APPLICATION,
                installed=is_software_installed(Path(data)),
                running=WindowsOsUtils.is_exe_running(Path(data)),
                version=WindowsOsUtils.get_windows_exe_version(Path(data)),
            )
            data_objs.append(obj)

        return data_objs


class TaskGetSnapshots(CatalogueTask):
    """Read one catalogue view and check its associated local folders on the worker."""

    def __init__(self, catalogue: SnapshotCatalogue):
        self.catalogue = catalogue
        super().__init__(tr("Retrieving saved snapshots"), self._get_overview)

    def _get_overview(self):
        """Load catalogue data and snapshot folder reachability in the refresh worker."""
        overview = self.catalogue.get_overview()
        path_reachability: dict[str, bool] = {}
        availability: dict[str, tuple[int, int]] = {}
        installed_copy_paths: dict[str, list[Path] | None] = {}
        shared_client = self.catalogue.settings.client_state_directory is not None
        for snapshot in overview.snapshots:
            total = len(snapshot.directories)
            available = 0
            try:
                client_paths = self.catalogue.get_client_paths(snapshot.id) if shared_client else {}
            except Exception as error:
                logger.warning(
                    "Could not read local folder mapping snapshot={} error={}",
                    snapshot.id,
                    error,
                )
                client_paths = {}
            for association in snapshot.directories:
                path = (
                    client_paths.get(association.folder_id)
                    if shared_client
                    else Path(association.original_path)
                )
                if path is not None:
                    path_key = str(path)
                    if path_key not in path_reachability:
                        path_reachability[path_key] = os.path.isdir(path)
                    available += path_reachability[path_key]
            availability[snapshot.id] = (available, total)
            try:
                installed_copy_paths[snapshot.id] = self.catalogue.get_removable_paths(snapshot.id)
            except Exception as error:
                logger.warning(
                    "Could not read local installation history snapshot={} error={}",
                    snapshot.id,
                    error,
                )
                installed_copy_paths[snapshot.id] = None
        return overview, availability, installed_copy_paths
