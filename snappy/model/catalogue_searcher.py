"""Coordinate snapshot searches and publish results through the Qt models."""

from dataclasses import replace

from loguru import logger
from pylizlib.core.os.snap import (
    QueryType,
    SearchTarget,
    Snapshot,
    SnapshotCatalogue,
    SnapshotSearcher,
    SnapshotSearchParams,
    SnapshotSearchResult,
)
from pylizlib.qt.handler.operation_core import Operation
from pylizlib.qt.handler.operation_domain import OperationInfo, OperationStatus
from pylizlib.qt.handler.operation_runner import OperationRunner, RunnerStatistics
from PySide6.QtCore import QObject, Signal

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.search_reports import (
    SearchOutcome,
    collect_search_results,
    operation_search_report,
)
from snappy.model.search_results import (
    RESULT_FILE_PATH_ROLE as RESULT_FILE_PATH_ROLE,
)
from snappy.model.search_results import (
    SearchResultsTableModel,
    SearchResultsTreeModel,
)
from snappy.model.search_task import SnapSearchTask


class InvalidRegexError(ValueError):
    """The regex query could not be compiled."""


class CatalogueSearcherModel(QObject):
    """Schedule searches for the current scope and publish progress and results.

    Signals:
        signal_search_started: Emitted when the search runner starts.
        signal_search_stopped: Emitted when a stop is requested.
        signal_search_finished: Emitted when the search runner completes all operations.
        signal_status_card_update(str, int, str): Emitted to update the main status card
            with a message, progress and ETA.
    """

    signal_search_started = Signal()
    signal_search_stopped = Signal()
    signal_search_finished = Signal(object)
    signal_status_card_update = Signal(str, int, str)

    def __init__(self, catalogue: SnapshotCatalogue, dash_model=None):
        """Connect the catalogue search runner to the result models and signals."""
        super().__init__()
        self.catalogue = catalogue
        self.dash_model = dash_model
        self.table_model = SearchResultsTableModel()
        self.tree_model_manager = SearchResultsTreeModel()
        self.runner = OperationRunner()

        self._current_message = tr("Waiting...")
        self._current_progress = 0
        self._current_eta = "--:--"
        self._search_active = False
        self._last_params: SnapshotSearchParams | None = None

        self.runner.runner_start.connect(self.signal_search_started)
        self.runner.runner_stop.connect(self.signal_search_stopped)
        self.runner.runner_finish.connect(self.on_runner_finished)
        self.runner.op_finished.connect(self.on_operation_finished)
        self.runner.op_update_status.connect(self.on_operation_status_changed)
        self.runner.op_update_progress.connect(self.on_operation_progress_changed)
        self.runner.task_start.connect(self.on_task_start)
        self.runner.task_update_message.connect(self.on_task_update_message)
        self.runner.runner_update_progress.connect(self.on_runner_progress)
        self.runner.op_eta_update.connect(self.on_eta_update)

        self._op_id_to_snap_id: dict[str, str] = {}
        self._scheduled_operations: list[Operation] = []

    @property
    def is_search_active(self) -> bool:
        """Whether a search is currently using the loaded snapshot scope."""
        return self._search_active

    def __get_runner_operations(self, params: SnapshotSearchParams) -> list[Operation]:
        """
        Creates a list of search operations for the runner.

        Args:
            params (SnapshotSearchParams): The search parameters to use for each operation.

        Returns:
            list[Operation]: A list of configured search operations.
        """
        ops = []
        self._op_id_to_snap_id.clear()
        for snap in self.table_model.get_data():
            current_task = SnapSearchTask(params=params, snapshot=snap, catalogue=self.catalogue)
            op = Operation(
                [current_task],
                OperationInfo(
                    delay_each_task=0.0,
                    name=f"Search in {snap.name})",
                    description="Searching snapshot contents",
                ),
            )
            self._op_id_to_snap_id[op.id] = snap.id
            ops.append(op)
        return ops

    def set_snapshots(self, snapshots: list[Snapshot]) -> bool:
        """Apply the selected snapshots to the search table."""
        if self._search_active:
            logger.info("Ignoring snapshot scope change while search is running.")
            return False

        self._last_params = None
        self.runner.clear()
        self._scheduled_operations.clear()
        self._op_id_to_snap_id.clear()
        self.tree_model_manager.clear()
        self.table_model.update_data(snapshots)
        self._current_message = tr("Waiting...")
        self._current_progress = 0
        self._current_eta = "--:--"
        self._emit_status_card_update()
        return True

    def search(
        self, text: str, query_type: QueryType, search_target: SearchTarget, extensions: list[str]
    ) -> bool:
        """
        Starts a new search operation.

        Resets the current state, creates search parameters and operations,
        and starts the operation runner.

        Args:
            text (str): The text or regex pattern to search for.
            query_type (QueryType): The type of query (TEXT or REGEX).
            search_target (SearchTarget): The target of the search (FILE_NAME or FILE_CONTENT).
            extensions (list[str]): A list of file extensions to filter by.

        Returns:
            bool: Whether a new search was started.
        """
        params = SnapshotSearchParams(
            query=text,
            query_type=query_type,
            search_target=search_target,
            extensions=extensions,
            max_results=app_settings.get(AppSettings.search_max_results),
            regex_timeout_seconds=app_settings.get(AppSettings.search_regex_timeout),
        )
        return self._start_search(params)

    def expand_search(self) -> bool:
        """Repeat the last query in this scope with twice as many candidate files."""
        params = self._last_params
        if params is None:
            return False
        return self._start_search(replace(params, max_files=params.max_files * 2))

    def _start_search(self, params: SnapshotSearchParams) -> bool:
        if self._search_active:
            logger.info("Ignoring search request because a search is already running.")
            return False

        if self.dash_model and self.dash_model.operation_active:
            return False

        try:
            SnapshotSearcher.validate_query(params)
        except ValueError as error:
            raise InvalidRegexError(str(error)) from error

        self.table_model.reset_search_state()
        self.tree_model_manager.clear()
        self._current_message = tr("Starting...")
        self._current_progress = 0
        self._current_eta = "--:--"
        self._emit_status_card_update()

        try:
            operations = self.__get_runner_operations(params)
            if not operations:
                logger.info("No snapshots are available for search.")
                self._current_message = tr("Waiting...")
                self._emit_status_card_update()
                return False

            self._search_active = True
            if self.dash_model:
                self.dash_model.operation_active = True
            self.runner.clear()
            self._scheduled_operations.clear()
            self.runner.adds(operations)
            self._scheduled_operations = operations
            logger.debug("Starting search operations in model")
            self._last_params = params
            self.runner.start()
            return True
        except Exception:
            self._search_active = False
            if self.dash_model:
                self.dash_model.operation_active = False
            self._current_message = tr("Waiting...")
            self._current_progress = 0
            self._current_eta = "--:--"
            self._emit_status_card_update()
            raise

    def stop_search(self):
        """Stops the ongoing search operation."""
        logger.debug("Stopping search operations in model")
        self.runner.stop()
        # Keep the flag set until runner_finish confirms all tasks have exited.

    def on_operation_status_changed(self, op_id: str, status: OperationStatus):
        """
        Slot to handle status changes for an operation. Updates the table view.

        Args:
            op_id (str): The ID of the operation that changed status.
            status (OperationStatus): The new status.
        """
        if op_id in self._op_id_to_snap_id:
            snap_id = self._op_id_to_snap_id[op_id]
            self.table_model.update_status_for_snapshot(snap_id, status.value)

    def on_operation_progress_changed(self, op_id: str, progress: int):
        """
        Slot to handle progress changes for an operation. Updates the table view.

        Args:
            op_id (str): The ID of the operation.
            progress (int): The new progress value (0-100).
        """
        if op_id in self._op_id_to_snap_id:
            snap_id = self._op_id_to_snap_id[op_id]
            self.table_model.update_progress_for_snapshot(snap_id, progress)

    def _emit_status_card_update(self):
        """Helper to emit the signal_status_card_update signal."""
        self.signal_status_card_update.emit(
            self._current_message, self._current_progress, self._current_eta
        )

    def on_task_start(self, task_name: str):
        """
        Slot to handle the start of a task. Updates the main status card.

        Args:
            task_name (str): The name of the task that started.
        """
        self._current_message = tr("Searching...")
        self._current_eta = "--:--"
        self._emit_status_card_update()

    def on_task_update_message(self, task_name: str, message: str):
        """
        Slot to handle a message update from a task. Updates the main status card.

        Args:
            task_name (str): The name of the task.
            message (str): The new message.
        """
        self._current_message = message
        self._emit_status_card_update()

    def on_runner_progress(self, progress: int):
        """
        Slot to handle overall progress updates from the runner.

        Args:
            progress (int): The overall progress percentage.
        """
        self._current_progress = progress
        self._emit_status_card_update()

    def on_eta_update(self, op_id: str, eta: str):
        """
        Slot to handle ETA updates from an operation. Updates the main status card.

        Args:
            op_id (str): The ID of the operation.
            eta (str): The new estimated time remaining string.
        """
        self._current_eta = eta
        self._emit_status_card_update()

    def on_runner_finished(self, statistics: RunnerStatistics):
        """Present the completed tasks' results and report incomplete outcomes."""
        outcome = SearchOutcome(cancelled=statistics.cancelled_operations > 0)
        snapshots = {snapshot.id: snapshot for snapshot in self.table_model.get_data()}
        try:
            groups = collect_search_results(
                statistics.operations, snapshots, self._op_id_to_snap_id, outcome
            )
            self.tree_model_manager.populate_from_results(groups)
        except Exception as error:
            logger.exception("Failed to assemble search results.")
            cause = str(error).strip() or tr("No error details available.")
            outcome.failures.append((tr("Unknown snapshot"), cause))
        finally:
            self._search_active = False
            if self.dash_model:
                self.dash_model.operation_active = False
            if outcome.cancelled:
                self._current_message = tr("Search cancelled")
            elif outcome.failures:
                self._current_message = tr("Search completed with errors")
            elif outcome.limited:
                self._current_message = tr("Search results are incomplete")
            self._current_eta = "--:--"
            self._emit_status_card_update()
            self.signal_search_finished.emit(outcome)

    def remove_snapshot(self, row: int):
        """Remove the selected row and its matches from the search views."""
        self._last_params = None
        self.table_model.remove_snapshot(row)
        snapshots = {snapshot.id: snapshot for snapshot in self.table_model.get_data()}
        groups = []
        for operation in self._scheduled_operations:
            snapshot = snapshots.get(self._op_id_to_snap_id.get(operation.id))
            if snapshot is not None:
                groups.append((snapshot, operation_search_report(operation).results))
        self.tree_model_manager.populate_from_results(groups)

    def get_results_for_snapshot(self, snap_id: str) -> list[SnapshotSearchResult]:
        """Return a copy of the matches for the given snapshot."""
        for op in self._scheduled_operations:
            if self._op_id_to_snap_id.get(op.id) == snap_id:
                return list(operation_search_report(op).results)
        return []

    def on_operation_finished(self, op: Operation):
        """
        Slot to handle the completion of a single search operation.

        Updates the results count for the corresponding snapshot in the table.

        Args:
            op (Operation): The operation that finished.
        """
        if op.id not in self._op_id_to_snap_id:
            return

        snap_id = self._op_id_to_snap_id[op.id]
        count_str = ""
        if op.is_completed():
            op_results = operation_search_report(op).results
            count_str = str(len(op_results))
        elif op.is_failed():
            count_str = "?"

        self.table_model.update_results_for_snapshot(snap_id, count_str)
