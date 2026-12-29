"""Store local search history and retain the result previews for each run."""

from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from snappy.application.app import HISTORY_DATABASE_FILENAME, PATH_SEARCHES
from snappy.application.i18n import tr
from snappy.core.search.history import SearchHistory, SearchRun
from snappy.core.search.history import SearchSnapshot as SearchSnapshot
from snappy.core.search.reports import SearchOutcome
from snappy.core.snap import Snapshot, SnapshotSearchResult


class SearchHistoryModel(QAbstractTableModel):
    HEADERS = ("Date and time", "Search text", "Status", "Matches", "Progress", "Duration")

    def __init__(self, path: Path | None = None):
        super().__init__()
        if path is None:
            self.path = PATH_SEARCHES / HISTORY_DATABASE_FILENAME
            self.searches_path = PATH_SEARCHES
        else:
            self.path = path
            self.searches_path = self.path.parent / "searches"
        self._history = SearchHistory(self.path, self.searches_path)

    @property
    def runs(self) -> list[SearchRun]:
        return self._history.runs

    @property
    def active(self) -> SearchRun | None:
        return self._history.active

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.runs)

    def columnCount(self, parent=QModelIndex()):
        return len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return tr(self.HEADERS[section])
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
        ):
            return None
        run = self.runs[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole and index.column() == 2 and run.detail:
            return run.detail
        return (
            run.date,
            run.query,
            tr(run.status),
            run.matches,
            f"{run.progress}%",
            "" if run.duration is None else tr("{seconds:.2f} s", seconds=run.duration),
        )[index.column()]

    def start(self, query: str, parameters: dict[str, object] | None = None):
        self.beginInsertRows(QModelIndex(), 0, 0)
        try:
            self._history.start(query, parameters)
        finally:
            self.endInsertRows()

    def set_progress(self, progress: int):
        if self.active is not None and self.active.progress != progress:
            self.active.progress = progress
            self._changed(4, 4)

    def set_detail(self, detail: str):
        if self.active is not None and self.active.detail != detail:
            self.active.detail = detail
            self._changed(2, 2)

    def add_matches(self, matches: int):
        if self.active is not None and matches:
            self.active.matches += matches
            self._changed(3, 3)

    def _changed(self, first: int, last: int):
        self.dataChanged.emit(self.index(0, first), self.index(0, last))

    def finish(
        self, outcome: SearchOutcome, groups: list[tuple[Snapshot, list[SnapshotSearchResult]]]
    ):
        if self.active is not None:
            self._history.finish(outcome, groups)
            self._changed(2, 5)

    def load_results(self, run: SearchRun):
        return self._history.load_results(run)

    def delete_run(self, run: SearchRun) -> bool:
        if not run.can_delete or not any(current is run for current in self.runs):
            return False
        self.beginResetModel()
        try:
            return self._history.delete_run(run)
        finally:
            self.endResetModel()

    def clear_all(self) -> None:
        if self.active is not None:
            raise RuntimeError(tr("Cannot clear search history while a search is running."))
        self.beginResetModel()
        try:
            self._history.clear_all()
        finally:
            self.endResetModel()
