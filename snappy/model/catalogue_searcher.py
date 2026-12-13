"""Coordinate snapshot searches and publish results through the Qt models."""

import re
from dataclasses import replace

from loguru import logger
from pylizlib.core.os.snap import (
    QueryType,
    SearchTarget,
    Snapshot,
    SnapshotCatalogue,
    SnapshotSearcher,
    SnapshotSearchParams,
)
from pylizlib.qt.handler.operation_core import Operation
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner, RunnerStatistics
from PySide6.QtCore import QObject, QTimer, Signal

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.search_history import SearchHistoryModel
from snappy.model.search_reports import (
    SearchOutcome,
    collect_search_results,
    operation_search_report,
)
from snappy.model.search_task import SnapSearchTask


class InvalidRegexError(ValueError):
    """The regex query could not be compiled."""


class CatalogueSearcherModel(QObject):
    """Run searches in the selected scope and record their progress and results."""

    signal_search_finished = Signal(object)

    def __init__(self, catalogue: SnapshotCatalogue, dash_model=None):
        """Connect the catalogue search runner to the result models and signals."""
        super().__init__()
        self.catalogue = catalogue
        self.dash_model = dash_model
        self.history = SearchHistoryModel()
        self._snapshots: list[Snapshot] = []
        self.runner = OperationRunner()
        self._search_timeout_timer = QTimer(self)
        self._search_timeout_timer.setSingleShot(True)
        self._search_timeout_timer.timeout.connect(self._on_search_timeout)
        self._search_active = False
        self._search_timed_out = False
        self._last_params: SnapshotSearchParams | None = None
        self._last_history_query: str | None = None
        self._last_history_parameters: dict[str, object] | None = None
        self._search_scope_snapshot_ids: list[str] | None = None
        self._op_id_to_snap_id: dict[str, str] = {}

        self.runner.runner_finish.connect(self.on_runner_finished)
        self.runner.op_finished.connect(self.on_operation_finished)
        self.runner.task_update_message.connect(self.on_task_update_message)
        self.runner.runner_update_progress.connect(self.history.set_progress)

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
        for snap in self._snapshots:
            current_task = SnapSearchTask(params=params, snapshot=snap, catalogue=self.catalogue)
            op = Operation(
                [current_task],
                OperationInfo(
                    delay_each_task=0.0,
                    name=tr("Search in {name}", name=snap.name),
                    description=tr("Searching snapshot contents"),
                ),
            )
            self._op_id_to_snap_id[op.id] = snap.id
            ops.append(op)
        return ops

    def set_snapshots(self, snapshots: list[Snapshot]) -> bool:
        """Apply the selected snapshots to the next search."""
        if self._search_active:
            logger.info("Ignoring snapshot scope change while search is running.")
            return False

        self._last_params = None
        self._last_history_query = None
        self._last_history_parameters = None
        self._search_scope_snapshot_ids = None
        self.runner.clear()
        self._op_id_to_snap_id.clear()
        self._snapshots = list(snapshots)
        return True

    def set_search_scope(self, snapshot_ids: set[str] | None) -> None:
        """Remember whether this search uses all snapshots or a specific selection."""
        self._search_scope_snapshot_ids = None if snapshot_ids is None else sorted(snapshot_ids)

    def search(
        self,
        text: str,
        query_type: QueryType,
        search_target: SearchTarget,
        extensions: list[str],
        ignore_case: bool = False,
        match_whole_word: bool = False,
    ) -> bool:
        """
        Starts a new search operation.

        Resets the current state, creates search parameters and operations,
        and starts the operation runner.

        Args:
            text (str): The text or regex pattern to search for.
            query_type (QueryType): The type of query (TEXT or REGEX).
            search_target (SearchTarget): The target to search (FILE_NAME, FILE_NAME_OR_PATH
                or FILE_CONTENT).
            extensions (list[str]): A list of file extensions to filter by.
            ignore_case (bool): Ignore letter case for literal text searches; ignored for regex
                searches.
            match_whole_word (bool): Require word boundaries around literal text queries.

        Returns:
            bool: Whether a new search was started.
        """
        is_text_query = query_type == QueryType.TEXT
        history_parameters: dict[str, object] = {
            "query_type": query_type.name,
            "search_target": search_target.name,
            "extensions": list(extensions),
            "ignore_case": ignore_case if is_text_query else False,
            "match_whole_word": match_whole_word if is_text_query else False,
        }
        effective_query = text
        effective_query_type = query_type
        effective_ignore_case = ignore_case if is_text_query else False
        if is_text_query and match_whole_word:
            escaped_query = re.escape(text)
            if ignore_case:
                escaped_query = f"(?fi:{escaped_query})"
            effective_query = rf"(?<!\w){escaped_query}(?!\w)"
            effective_query_type = QueryType.REGEX
            effective_ignore_case = False

        params = SnapshotSearchParams(
            query=effective_query,
            query_type=effective_query_type,
            search_target=search_target,
            extensions=extensions,
            ignore_case=effective_ignore_case,
            include_hidden=app_settings.get(AppSettings.search_include_hidden),
            max_results=app_settings.get(AppSettings.search_max_results),
            regex_timeout_seconds=app_settings.get(AppSettings.search_regex_timeout),
        )
        return self._start_search(params, text, history_parameters)

    def expand_search(self) -> bool:
        """Repeat the last query in this scope with twice as many candidate files."""
        params = self._last_params
        if params is None:
            return False
        return self._start_search(
            replace(params, max_files=params.max_files * 2),
            self._last_history_query,
            self._last_history_parameters,
        )

    def _start_search(
        self,
        params: SnapshotSearchParams,
        history_query: str | None = None,
        history_parameters: dict[str, object] | None = None,
    ) -> bool:
        if self._search_active:
            logger.info("Ignoring search request because a search is already running.")
            return False

        if self.dash_model and self.dash_model.operation_active:
            return False

        try:
            SnapshotSearcher.validate_query(params)
        except ValueError as error:
            raise InvalidRegexError(str(error)) from error

        try:
            operations = self.__get_runner_operations(params)
            if not operations:
                logger.info("No snapshots are available for search.")
                return False
            timeout_seconds = app_settings.get(AppSettings.search_max_duration_seconds)

            self._search_active = True
            self._search_timed_out = False
            if self.dash_model:
                self.dash_model.operation_active = True
            self.runner.clear()
            self.runner.adds(operations)
            logger.debug("Starting search operations in model")
            self._last_params = params
            saved_parameters = dict(history_parameters or {})
            saved_parameters.update(
                {
                    "query_type": saved_parameters.get("query_type", params.query_type.name),
                    "search_target": saved_parameters.get(
                        "search_target", params.search_target.name
                    ),
                    "extensions": saved_parameters.get("extensions", list(params.extensions)),
                    "ignore_case": saved_parameters.get("ignore_case", params.ignore_case),
                    "match_whole_word": saved_parameters.get("match_whole_word", False),
                    "snapshot_ids": self._search_scope_snapshot_ids,
                    "max_duration_seconds": timeout_seconds,
                }
            )
            self.history.start(
                history_query if history_query is not None else params.query,
                saved_parameters,
            )
            self._search_timeout_timer.start(int(timeout_seconds * 1000))
            self.runner.start()
            self._last_history_query = (
                history_query if history_query is not None else params.query
            )
            self._last_history_parameters = dict(saved_parameters)
            return True
        except Exception as error:
            self._search_timeout_timer.stop()
            self.history.finish(SearchOutcome(failures=[(tr("Search"), str(error))]), [])
            self._search_active = False
            if self.dash_model:
                self.dash_model.operation_active = False
            raise

    def stop_search(self):
        """Stops the ongoing search operation."""
        logger.debug("Stopping search operations in model")
        self._search_timeout_timer.stop()
        self.runner.stop()
        # Keep the flag set until runner_finish confirms all tasks have exited.

    def _on_search_timeout(self):
        """Request cooperative cancellation after the configured total duration."""
        if not self._search_active:
            return
        self._search_timed_out = True
        self.history.set_detail(
            tr(
                "The search timed out. Waiting for active tasks to stop; "
                "partial results will be kept."
            )
        )
        logger.info("Search exceeded its maximum duration; requesting cancellation")
        self.runner.stop()

    def on_task_update_message(self, _task_name: str, message: str):
        if self._search_active:
            self.history.set_detail(message)

    def on_runner_finished(self, statistics: RunnerStatistics):
        """Present the completed tasks' results and report incomplete outcomes."""
        self._search_timeout_timer.stop()
        outcome = SearchOutcome(
            cancelled=statistics.cancelled_operations > 0,
            timed_out=self._search_timed_out,
        )
        snapshots = {snapshot.id: snapshot for snapshot in self._snapshots}
        groups = []
        try:
            groups = collect_search_results(
                statistics.operations, snapshots, self._op_id_to_snap_id, outcome
            )
        except Exception as error:
            logger.exception("Failed to assemble search results.")
            cause = str(error).strip() or tr("No error details available.")
            outcome.failures.append((tr("Unknown snapshot"), cause))
        finally:
            self._search_active = False
            if self.dash_model:
                self.dash_model.operation_active = False
            by_snapshot = {snapshot.id: matches for snapshot, matches in groups}
            self.history.finish(
                outcome,
                [
                    (snapshot, by_snapshot.get(snap_id, []))
                    for snap_id, snapshot in snapshots.items()
                ],
            )
            self.signal_search_finished.emit(outcome)

    def on_operation_finished(self, operation: Operation):
        if operation.id in self._op_id_to_snap_id and operation.is_completed():
            self.history.add_matches(len(operation_search_report(operation).results))
