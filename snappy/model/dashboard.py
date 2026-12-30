from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner, RunnerStatistics
from PySide6.QtCore import QObject, Signal, Slot

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.monitoring import SoftwareData
from snappy.core.snap import SnapshotCatalogue, SnapshotInstallMetadataError
from snappy.model.catalogue.configuration import catalogue_from_saved_configuration
from snappy.model.catalogue.operations import CatalogueOperationCoordinator
from snappy.model.catalogue.tasks import CatalogueTask
from snappy.model.snappy_update import TaskGetMonitoredSoftware, TaskGetSnapshots

if TYPE_CHECKING:
    from snappy.core.snap import Snapshot, SnapshotBackupInfo, SnapshotCatalogueStatistics


@dataclass
class SnappyData:
    """
    Data class representing the overall application data model.

    This class holds the state for monitored software, monitored services,
    and all tracked snapshot data.
    """

    monitored_software: list[SoftwareData] | None = None
    monitored_services: list[SoftwareData] | None = None
    snapshots: list[Snapshot] = field(default_factory=list)
    home_statistics: SnapshotCatalogueStatistics | None = None
    backup_count: int | None = None
    backups: list[SnapshotBackupInfo] | None = None
    unreadable_snapshots: tuple[tuple[Path, str], ...] = ()
    associated_folder_availability: dict[str, tuple[int, int]] = field(default_factory=dict)
    installed_copy_paths: dict[str, list[Path] | None] = field(default_factory=dict)


# noinspection PyMethodMayBeStatic
class DashboardModel(QObject):
    """Cache catalogue data and expose operation feedback to dashboard views."""

    signal_on_update_started = Signal(str)
    signal_on_update_complete = Signal()
    signal_on_update_already_running = Signal()
    signal_on_operation_update = Signal(object)
    _worker_operation_update = Signal(object)
    signal_on_updated_data_available = Signal(SnappyData)
    signal_on_catalogue_invalidated = Signal()
    signal_on_heavy_operation_success = Signal(str, str)
    signal_on_heavy_operation_error = Signal(str, str)
    signal_on_heavy_operation_warning = Signal(str, str)

    def __init__(self, catalogue: SnapshotCatalogue | None = None):
        """Set up catalogue access, workers and the dashboard's Qt signals."""
        super().__init__()
        self.cached_data: SnappyData | None = None
        self._catalogue_reload_pending = False
        self.snap_catalogue = catalogue or catalogue_from_saved_configuration()
        self.task_monitored_soft = TaskGetMonitoredSoftware()
        self.task_snap = TaskGetSnapshots(self.snap_catalogue)
        self._worker_operation_update.connect(self._forward_operation_update)
        self.task_snap.on_update = self._worker_operation_update.emit
        self._operations = CatalogueOperationCoordinator(self._worker_operation_update.emit)
        self.operation_info = OperationInfo(
            name=tr("Dashboard Update"),
            description=tr("Dashboard data update"),
            delay_each_task=0.1,
        )
        self.runner = OperationRunner(abort_all_on_error=True)
        self.runner.runner_start.connect(self.on_runner_started)
        self.runner.runner_stop.connect(self.on_runner_stopped)
        self.runner.runner_finish.connect(self.on_runner_finished)

    @property
    def operation_active(self) -> bool:
        """Expose the busy flag shared by the refresh, actions, search and settings."""
        return self._operations.active

    @operation_active.setter
    def operation_active(self, active: bool) -> None:
        self._operations.active = active

    def run_heavy_operation(
        self,
        op_name: str,
        op_desc: str,
        func: Callable[[], object],
        success_msg_title: str = "",
        success_msg: str = "",
        update_dashboard: bool = True,
        error_msg_title: str = "",
        error_msg_template: str = "",
        *,
        show_result_message: bool = False,
        on_result: Callable | None = None,
        on_incomplete: Callable | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ):
        """Start a catalogue action and report its outcome through dashboard signals.

        Args:
            op_name (str): The name of the operation.
            op_desc (str): A description of what the operation does.
            func (Callable[[], object]): The worker action.
            success_msg_title (str): Title for the default success message.
            success_msg (str): Body for the default success message.
            update_dashboard (bool): Refresh the dashboard after success or failure.
            error_msg_title (str): Custom failure title. An empty title uses "Error".
            error_msg_template (str): Custom failure message with an {error} placeholder.
            show_result_message (bool): Use the task's (title, message) for success feedback.
            on_result (Callable | None): Receive a successful result on the GUI thread after
                the worker is released. A requested refresh starts before this callback.
            is_cancelled (Callable | None): External Stop predicate for safe catalogue checkpoints.

        Returns:
            bool: Whether the action was started.
        """
        if self.operation_active:
            self.signal_on_update_already_running.emit()
            if on_incomplete:
                on_incomplete(RuntimeError(tr("Another catalogue operation is running.")))
            return False
        if self._catalogue_reload_pending:
            self.signal_on_heavy_operation_error.emit(
                tr("Catalogue Error"),
                tr("Reload the new catalogue with F5 before starting operations."),
            )
            if on_incomplete:
                on_incomplete(RuntimeError(tr("Reload the catalogue before installing.")))
            return False

        def on_finish(stats: RunnerStatistics, task: CatalogueTask) -> None:
            cancelled = getattr(stats, "cancelled_operations", 0)
            failed = stats.has_ops_failed()
            if failed:
                error = stats.get_first_error()
                logger.error(f"Error during {op_name}: {error}")
                if (
                    isinstance(error, SnapshotInstallMetadataError)
                    and error.metadata_field == "root_mode"
                ):
                    self.signal_on_heavy_operation_warning.emit(
                        tr("Installed locally"),
                        tr(
                            "The folders were installed. Snappy will retry applying the directory "
                            "permissions when the catalogue is opened again."
                        ),
                    )
                elif isinstance(error, SnapshotInstallMetadataError):
                    self.signal_on_heavy_operation_warning.emit(
                        tr("Installed locally; shared update pending"),
                        tr(
                            "The folders were installed on this PC, but the shared catalogue "
                            "update ({field}) is pending. This profile will retry it when the "
                            "catalogue is opened again.",
                            field=error.metadata_field,
                        ),
                    )
                else:
                    self.__report_heavy_operation_error(error, error_msg_title, error_msg_template)
            elif not cancelled:
                if show_result_message and task.result is not None:
                    self.signal_on_heavy_operation_success.emit(*task.result)
                elif success_msg_title and success_msg:
                    self.signal_on_heavy_operation_success.emit(success_msg_title, success_msg)

            self.operation_active = False
            if update_dashboard and not cancelled:
                self.update()
            else:
                self.signal_on_update_complete.emit()
            if (cancelled or failed) and on_incomplete is not None:
                on_incomplete(error if failed else None)
            if not (cancelled or failed) and on_result is not None:
                try:
                    on_result(task.result)
                finally:
                    task.result = None

        def on_launch_error(error: Exception) -> None:
            logger.error(f"Error launching {op_name}: {error}")
            self.__report_heavy_operation_error(error, error_msg_title, error_msg_template)

        started = self._operations.start_action(
            op_name,
            op_desc,
            func,
            on_started=self.signal_on_update_started.emit,
            on_finished=on_finish,
            on_launch_error=on_launch_error,
            is_cancelled=is_cancelled,
        )
        if not started:
            self.signal_on_update_complete.emit()
            if on_incomplete:
                on_incomplete(RuntimeError(tr("The catalogue operation could not start.")))
        return started

    def __report_heavy_operation_error(self, error: object, title: str, template: str) -> None:
        """Use the same message formatting for launch and worker failures."""
        error_title = title or tr("Error")
        error_message = (
            template.format(error=str(error))
            if template
            else tr("An error occurred: {error}", error=str(error))
        )
        self.signal_on_heavy_operation_error.emit(error_title, error_message)

    @Slot(object)
    def _forward_operation_update(self, update):
        """Deliver worker feedback on the GUI thread."""
        self.signal_on_operation_update.emit(update)

    def cancel_catalogue_wait(self):
        """Cancel the current worker if the library is still waiting for access."""
        self._operations.cancel_wait()

    def get_cached_data(self) -> SnappyData | None:
        """
        Retrieves the most recently cached dashboard data.

        Returns:
            SnappyData | None: The cached data, or None if no data has been fetched yet.
        """
        return self.cached_data

    def invalidate_catalogue_data(self):
        """Discard the previous catalogue data before reading a newly selected path."""
        self.cached_data = None
        self._catalogue_reload_pending = True
        self.signal_on_catalogue_invalidated.emit()

    def update(self) -> bool:
        """
        Triggers an asynchronous update of the dashboard data by retrieving snapshots.

        Returns:
            bool: Whether a new dashboard update was started.
        """
        if self.operation_active:
            logger.info(
                "Ignoring dashboard update request because an operation is already running."
            )
            self.signal_on_update_already_running.emit()
            return False

        try:
            # Executable monitoring remains implemented but is intentionally inactive.
            self._operations.start_refresh(self.runner, self.task_snap, self.operation_info)
            return True

        except Exception as e:
            self.signal_on_update_complete.emit()
            logger.error(f"Error launching update: {e}")
            self.__report_update_error(e)
            return False

    def __report_update_error(self, error: object):
        """Notify the UI that the latest refresh failed and cached data may be stale."""
        self.signal_on_heavy_operation_error.emit(
            tr("Update error"),
            tr(
                "Dashboard refresh failed. The displayed data may be outdated. Error: {error}",
                error=str(error),
            ),
        )

    def on_runner_started(self):
        """
        Slot called when the main update runner starts execution. Emits relevant signals to UI.
        """
        logger.info("Dashboard update started.")
        self.signal_on_update_started.emit(tr("Updating dashboard data..."))

    def on_runner_stopped(self):
        """
        Slot called when the main update runner stops execution prematurely.
        """
        logger.info("Dashboard update stopped.")
        # runner_stop is only a request; runner_finish confirms the tasks have exited.

    def on_runner_finished(self, stats: RunnerStatistics):
        """Update the cached catalogue data and signal that the refresh is complete.

        Args:
            stats (RunnerStatistics): The statistics and results from the completed operation.
        """
        error_to_report: object | None = None
        try:
            logger.info("Dashboard update completed.")
            if stats.has_ops_failed():
                error_to_report = stats.get_first_error()
                logger.error(f"Error during dashboard update: {error_to_report}")
                return

            if getattr(stats, "cancelled_operations", 0):
                return

            logger.debug("Dashboard update successfully completed, fetching data...")
            op = stats.operations[0]
            overview, associated_folder_availability, installed_copy_paths = (
                op.get_task_result_by_id(self.task_snap.id)
            )
            data = SnappyData(
                snapshots=overview.snapshots,
                monitored_software=[],
                home_statistics=overview.statistics,
                backup_count=overview.backup_count,
                backups=overview.backups,
                unreadable_snapshots=getattr(overview, "unreadable_snapshots", ()),
                associated_folder_availability=associated_folder_availability,
                installed_copy_paths=installed_copy_paths,
            )
            self.cached_data = data
            self._catalogue_reload_pending = False
            self.signal_on_updated_data_available.emit(data)
        except Exception as error:
            error_to_report = error
            logger.error(f"Error processing dashboard update: {error}")
        finally:
            self._operations.release()
            self.signal_on_update_complete.emit()
            if error_to_report is not None:
                self.__report_update_error(error_to_report)

    @Slot(int, int)
    def save_window_size(self, width: int, height: int) -> None:
        """Persist the dimensions together after a manual resize."""
        if width == app_settings.get(AppSettings.window_width) and height == app_settings.get(
            AppSettings.window_height
        ):
            return

        app_settings.set(AppSettings.window_width, width, save=False)
        app_settings.set(AppSettings.window_height, height, save=False)
        app_settings.save()
