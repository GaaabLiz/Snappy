import os
from pathlib import Path

from loguru import logger
from pylizlib.core.os.commands import is_software_installed
from pylizlib.core.os.snap import SnapshotCatalogue
from pylizlib.core.os.windows.processes import WindowsOsUtils
from pylizlib.qt.handler.operation_core import Task
from pylizlib.qtfw.domain.sw import SoftwareData
from qfluentwidgets import FluentIcon

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.operation import CatalogueTask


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
        for snapshot in overview.snapshots:
            total = len(snapshot.directories)
            available = 0
            for association in snapshot.directories:
                path = association.original_path
                if path not in path_reachability:
                    path_reachability[path] = os.path.isdir(path)
                available += path_reachability[path]
            availability[snapshot.id] = (available, total)
        return overview, availability
