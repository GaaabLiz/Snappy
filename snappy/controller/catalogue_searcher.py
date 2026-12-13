import os
import sqlite3
from collections.abc import Callable

from loguru import logger
from pylizlib.core.os.snap import QueryType, SearchTarget, Snapshot, SnapshotCatalogue
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.catalogue_searcher import (
    CatalogueSearcherModel,
    InvalidRegexError,
    SearchOutcome,
)
from snappy.model.history import ActionCategory, ActionType, log_action
from snappy.model.search_results import SearchResultsTreeModel
from snappy.view.catalogue_searcher import CatalogueSearcherView, SearchResultsWindow


class CatalogueSearcherController:
    """
    Controller for the catalogue searcher component.

    This class connects the CatalogueSearcherView (the UI) with the
    CatalogueSearcherModel (the business logic and data). It handles user
    interactions from the view and invokes the corresponding actions in the model.
    """

    def __init__(self, catalogue: SnapshotCatalogue, parent=None, dash_model=None):
        """
        Initializes the CatalogueSearcherController.

        Args:
            catalogue (SnapshotCatalogue): The catalogue data source.
            parent (QWidget, optional): The parent widget. Defaults to None.
        """
        self.view = CatalogueSearcherView(parent)
        self.model = CatalogueSearcherModel(catalogue, dash_model)
        self._snapshots: list[Snapshot] = []
        self._selected_ids: set[str] | None = None

        self.view.setModel(self.model.history)
        self.model.signal_search_finished.connect(self._on_search_finished)
        self.view.action_start.triggered.connect(self._perform_search)
        self.view.action_stop.triggered.connect(self._stop_search)
        self.view.signal_search_run_opened.connect(self._open_search_results)
        delete_signal = getattr(self.view, "signal_search_run_delete_requested", None)
        if delete_signal is not None:
            delete_signal.connect(self._delete_search_run)
        parameters_signal = getattr(self.view, "signal_search_parameters_requested", None)
        if parameters_signal is not None:
            parameters_signal.connect(self._restore_search_parameters)
        self.view.signal_snapshot_filter_changed.connect(self._on_snapshot_filter_changed)

    def _on_snapshot_filter_changed(self, snap_ids: list[str]):
        """Apply the dropdown selection to the cached catalogue."""
        if self.model.is_search_active:
            self.view.update_snapshot_menu(self._snapshots, self._selected_ids)
            return
        self._selected_ids = set(snap_ids) if snap_ids else None
        self._apply_scope()

    def _on_file_double_clicked(self, file_path: str):
        """
        Handles the double-click event on a file in the results tree.
        Attempts to open the file with the default system application.

        Args:
            file_path (str): The path to the file to open.
        """
        logger.info(f"Opening file in search results: {file_path}")
        if os.path.isfile(file_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(file_path))
        elif os.path.isdir(file_path):
            logger.warning(f"Cannot open directory in _on_file_double_clicked: {file_path}")

    def _on_tree_open_parent_folder(self, file_path: str):
        """
        Handles the context menu action to open the parent folder of a file.

        Args:
            file_path (str): The path to the file whose parent folder should be opened.
        """
        logger.info(f"Opening parent folder for file {file_path}")
        parent_dir = os.path.dirname(file_path)
        if os.path.exists(parent_dir):
            QDesktopServices.openUrl(QUrl.fromLocalFile(parent_dir))

    def _open_search_results(self, row: int):
        run = self.model.history.runs[row]
        if not run.can_open:
            return

        try:
            groups = self.model.history.load_results(run)
        except (OSError, sqlite3.Error, ValueError) as error:
            message = tr("Could not load saved search results: {error}", error=str(error))
            MessageBox(tr("Search error"), message, self.view).exec()
            return

        results = SearchResultsTreeModel()
        results.populate_from_results(
            groups,
            include_empty=not app_settings.get(AppSettings.search_hide_empty_snapshots),
        )
        window = SearchResultsWindow(run.query, self.view, results)
        window.signal_file_double_clicked.connect(self._on_file_double_clicked)
        window.signal_tree_open_parent_folder.connect(self._on_tree_open_parent_folder)
        window.show()

    def _delete_search_run(self, run):
        """Confirm and remove the selected search run from local history storage."""
        if not getattr(run, "can_delete", False):
            return

        message_box = MessageBox(
            tr("Delete saved search"),
            tr("Are you sure you want to delete this saved search and its local results?"),
            self.view,
        )
        message_box.yesButton.setText(tr("Delete search result"))
        message_box.cancelButton.setText(tr("Cancel"))
        if not message_box.exec():
            return

        try:
            deleted = self.model.history.delete_run(run)
        except (OSError, sqlite3.Error) as error:
            MessageBox(
                tr("Search deletion error"),
                tr("Could not delete the saved search: {error}", error=str(error)),
                self.view,
            ).exec()
            return
        if deleted:
            log_action(ActionCategory.SEARCH, ActionType.SEARCH_SAVED_RUN_DELETED)

    def clear_search_history(self):
        """Confirm and clear all saved searches and their exported result files."""
        dialog_parent = self.view.window()
        if self.model.is_search_active:
            MessageBox(
                tr("Search in progress"),
                tr("Stop the current search before clearing search history."),
                dialog_parent,
            ).exec()
            return

        confirmation = MessageBox(
            tr("Clear search history"),
            tr("This permanently deletes all saved searches and their local result files."),
            dialog_parent,
        )
        confirmation.yesButton.setText(tr("Clear history"))
        confirmation.cancelButton.setText(tr("Cancel"))
        if not confirmation.exec():
            return

        run_count = len(self.model.history.runs)
        try:
            self.model.history.clear_all()
        except (OSError, sqlite3.Error, RuntimeError) as error:
            MessageBox(
                tr("Search history deletion error"),
                tr("Could not clear search history: {error}", error=str(error)),
                dialog_parent,
            ).exec()
            return

        log_action(
            ActionCategory.SEARCH,
            ActionType.SEARCH_HISTORY_CLEARED,
            f"runs={run_count}",
        )

        InfoBar.success(
            title=tr("Search history cleared"),
            content=tr("All saved searches and result files have been deleted."),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=dialog_parent,
        )

    def _restore_search_parameters(self, run):
        """Restore the selected search's saved controls and snapshot scope."""
        if self.model.is_search_active:
            return

        parameters = getattr(run, "parameters", None)
        if not isinstance(parameters, dict):
            return

        try:
            query_type = QueryType[parameters["query_type"]]
            search_target = SearchTarget[parameters["search_target"]]
            extensions = parameters["extensions"]
            snapshot_ids = parameters["snapshot_ids"]
            ignore_case = parameters.get("ignore_case", False)
            match_whole_word = parameters.get("match_whole_word", False)
            if not isinstance(extensions, list) or not all(
                isinstance(extension, str) for extension in extensions
            ):
                raise ValueError(tr("Invalid extension filters"))
            if not isinstance(ignore_case, bool):
                raise ValueError(tr("Invalid case-insensitive search setting"))
            if not isinstance(match_whole_word, bool):
                raise ValueError(tr("Invalid whole-word search setting"))
            if snapshot_ids is not None and (
                not isinstance(snapshot_ids, list)
                or not all(isinstance(snapshot_id, str) for snapshot_id in snapshot_ids)
            ):
                raise ValueError(tr("Invalid snapshot selection"))
        except (KeyError, TypeError, ValueError) as error:
            MessageBox(
                tr("Search parameters error"),
                tr("Could not restore search parameters: {error}", error=str(error)),
                self.view,
            ).exec()
            return

        self._selected_ids = None if snapshot_ids is None else set(snapshot_ids)
        self._apply_scope()
        self.view.set_search_parameters(
            run.query, query_type, search_target, extensions, ignore_case, match_whole_word
        )

    def _perform_search(self):
        """
        Gathers search parameters from the view and triggers a search in the model.
        """
        if self.model.is_search_active:
            return

        search_text = self.view.search_bar.text()
        if not search_text.strip():
            m = MessageBox(
                tr("Missing text"), tr("Please enter a text before starting the search."), self.view
            )
            m.exec()
            return

        query_type = self.view.get_selected_query_type()
        search_target = self.view.get_selected_search_target()
        extensions = self.view.get_selected_extensions()
        get_ignore_case = getattr(self.view, "get_ignore_case", lambda: False)
        get_match_whole_word = getattr(self.view, "get_match_whole_word", lambda: False)
        ignore_case = get_ignore_case() and query_type == QueryType.TEXT
        match_whole_word = get_match_whole_word() and query_type == QueryType.TEXT

        def start_search() -> bool:
            if ignore_case or match_whole_word:
                return self.model.search(
                    search_text,
                    query_type,
                    search_target,
                    extensions,
                    ignore_case=ignore_case,
                    match_whole_word=match_whole_word,
                )
            return self.model.search(search_text, query_type, search_target, extensions)

        self._start_search(
            start_search,
            f"query={search_text}",
        )

    def _start_search(self, start: Callable[[], bool], history_detail: str):
        try:
            search_started = start()
        except InvalidRegexError as error:
            message = tr("Invalid regular expression: {error}", error=str(error))
            MessageBox(tr("Invalid regular expression"), message, self.view).exec()
            return
        except Exception as error:
            logger.exception("Failed to start catalogue search")
            log_action(ActionCategory.SEARCH, ActionType.SEARCH_FAILED, str(error))
            message = tr("The search could not be started: {error}", error=str(error))
            MessageBox(tr("Search error"), message, self.view).exec()
            return

        if not search_started:
            return

        self.view.set_operation_status(True)
        self.view.action_start.setEnabled(False)
        self.view.action_stop.setEnabled(True)
        log_action(ActionCategory.SEARCH, ActionType.SEARCH_STARTED, history_detail)

    def _stop_search(self):
        """Stops the search operation in the model and updates the UI state."""
        logger.info("Search interrupted by user")
        self.model.stop_search()
        # Controls are restored by _on_search_finished once the worker has exited.
        self.view.action_stop.setEnabled(False)

    def _on_search_finished(self, outcome: SearchOutcome):
        """Restore controls and record how the search ended."""
        self.view.set_operation_status(False)
        self.view.action_start.setEnabled(True)
        self.view.action_stop.setEnabled(False)

        details = outcome.failures + outcome.limited
        if outcome.timed_out:
            log_action(ActionCategory.SEARCH, ActionType.SEARCH_STOPPED, "timeout")
            return
        if outcome.cancelled:
            log_action(ActionCategory.SEARCH, ActionType.SEARCH_STOPPED, "")
            return
        if not details:
            log_action(ActionCategory.SEARCH, ActionType.SEARCH_COMPLETED, "")
            return

        if outcome.failures:
            title = tr("Search completed with errors")
            action = ActionType.SEARCH_COMPLETED_WITH_ERRORS
        else:
            title = tr("Search results are incomplete")
            action = ActionType.SEARCH_PARTIAL
        log_action(
            ActionCategory.SEARCH,
            action,
            f"failed_snapshots={len(outcome.failures)}, limits_reached={len(outcome.limited)}",
        )
        message = "\n\n".join(f"• {snapshot_name}\n{cause}" for snapshot_name, cause in details)
        warning = MessageBox(title, message, self.view)
        if not outcome.file_limit_exceeded:
            warning.exec()
            return
        warning.yesButton.setText(tr("Expand search"))
        warning.cancelButton.setText(tr("Close"))
        warning.yesButton.setAutoDefault(False)
        warning.cancelButton.setDefault(True)
        warning.cancelButton.setFocus()
        if warning.exec():
            QTimer.singleShot(
                0,
                self.view,
                lambda: self._start_search(self.model.expand_search, tr("Expand search")),
            )

    def update_snapshots(self, snapshots: list[Snapshot], *, reset_scope: bool = False):
        """Refresh available snapshots, resetting the filter when switching catalogues."""
        if reset_scope:
            self._selected_ids = None
        self._snapshots = snapshots
        self._apply_scope()

    def open(self, snapshot_or_snapshots: Snapshot | list[Snapshot] | None = None):
        """Open the search page with the explicitly requested scope."""
        if self.model.is_search_active:
            return
        if snapshot_or_snapshots is None:
            self._selected_ids = None
        else:
            snapshots = (
                snapshot_or_snapshots
                if isinstance(snapshot_or_snapshots, list)
                else [snapshot_or_snapshots]
            )
            self._selected_ids = {snapshot.id for snapshot in snapshots}
        self._apply_scope()

    def _apply_scope(self):
        visible = (
            self._snapshots
            if self._selected_ids is None
            else [snapshot for snapshot in self._snapshots if snapshot.id in self._selected_ids]
        )
        if self.model.set_snapshots(visible):
            set_search_scope = getattr(self.model, "set_search_scope", None)
            if set_search_scope is not None:
                set_search_scope(self._selected_ids)
            self.view.update_snapshot_menu(self._snapshots, self._selected_ids)
