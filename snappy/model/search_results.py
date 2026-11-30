"""Qt models for snapshot search status and the grouped result tree."""

from collections import Counter

from pylizlib.core.os.snap import Snapshot, SnapshotSearchResult
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel

from snappy.application.i18n import tr

RESULT_FILE_PATH_ROLE = Qt.ItemDataRole.UserRole + 1


class SearchResultsTableModel(QAbstractTableModel):
    """List the snapshots in scope with their search status, counts and progress."""

    def __init__(self, parent=None):
        """
        Initializes the SearchResultsTableModel.

        Args:
            parent (QObject, optional): The parent object. Defaults to None.
        """
        super().__init__(parent)
        self._headers = [
            tr("Snapshot name"),
            tr("Status"),
            tr("Values found"),
            tr("Progress"),
            "ETA",
        ]
        self._data: list[Snapshot] = []
        self._progress_data = {}
        self._status_data = {}
        self._results_count_data = {}

    def rowCount(self, parent=QModelIndex()):
        """Returns the number of rows in the model."""
        return len(self._data)

    def columnCount(self, parent=QModelIndex()):
        """Returns the number of columns in the model."""
        return len(self._headers)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """
        Returns the data for a given index and role.

        Args:
            index (QModelIndex): The index to retrieve data for.
            role (Qt.ItemDataRole): The role for which to retrieve data.

        Returns:
            Any: The data for the specified index and role.
        """
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None

        snapshot = self._data[index.row()]
        col = index.column()

        if col == 0:
            return snapshot.name
        elif col == 1:
            return self._status_data.get(snapshot.id, tr("Pending"))
        elif col == 2:
            return self._results_count_data.get(snapshot.id, "")
        elif col == 3:
            progress = self._progress_data.get(snapshot.id, 0)
            return f"{progress}%"
        elif col == 4:
            return "--"  # ETA
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        """Returns the header data for a given section, orientation, and role."""
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self._headers[section]
        return None

    def update_data(self, new_data: list[Snapshot]):
        """
        Updates the model's data with a new list of snapshots and notifies the view.

        Args:
            new_data (list[Snapshot]): The new list of snapshots to display.
        """
        self.beginResetModel()
        self._data = list(new_data)
        self._progress_data.clear()
        self._status_data.clear()
        self._results_count_data.clear()
        self.endResetModel()

    def remove_snapshot(self, row: int):
        """
        Removes a snapshot from the model at the given row.

        Args:
            row (int): The row index of the snapshot to remove.
        """
        if 0 <= row < self.rowCount():
            self.beginRemoveRows(QModelIndex(), row, row)
            del self._data[row]
            self.endRemoveRows()

    def reset_search_state(self):
        """Resets the progress, status, and results data for all rows."""
        if not self._data:
            return
        self._progress_data.clear()
        self._status_data.clear()
        self._results_count_data.clear()
        # Emit dataChanged for all rows and the relevant columns (status, progress, results)
        top_left = self.index(0, 1)
        bottom_right = self.index(self.rowCount() - 1, 3)
        self.dataChanged.emit(top_left, bottom_right, [Qt.ItemDataRole.DisplayRole])

    def get_data(self) -> list[Snapshot]:
        """
        Returns the list of all snapshots currently in the model.

        Returns:
            list[Snapshot]: The list of snapshots.
        """
        return self._data

    def _emit_data_changed(self, snap_id: str, column: int):
        """
        Helper method to emit dataChanged for a specific snapshot and column.
        """
        for i, snapshot in enumerate(self._data):
            if snapshot.id == snap_id:
                index = self.index(i, column)
                self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole])
                return

    def update_progress_for_snapshot(self, snap_id: str, progress: int):
        """
        Finds a snapshot by its ID and updates its progress percentage.

        Args:
            snap_id (str): The ID of the snapshot to update.
            progress (int): The new progress value (0-100).
        """
        self._progress_data[snap_id] = progress
        self._emit_data_changed(snap_id, 3)

    def update_status_for_snapshot(self, snap_id: str, status: str):
        """
        Finds a snapshot by its ID and updates its status message.

        Args:
            snap_id (str): The ID of the snapshot to update.
            status (str): The new status string.
        """
        self._status_data[snap_id] = status
        self._emit_data_changed(snap_id, 1)

    def update_results_for_snapshot(self, snap_id: str, count: str):
        """
        Finds a snapshot by its ID and updates its results count.

        Args:
            snap_id (str): The ID of the snapshot to update.
            count (str): The new results count as a string.
        """
        self._results_count_data[snap_id] = count
        self._emit_data_changed(snap_id, 2)


class SearchResultsTreeModel:
    """Group matches by snapshot, file and line for both search result views."""

    def __init__(self):
        """Initializes the SearchResultsTreeModel."""
        self.model = QStandardItemModel()
        self.model.setHorizontalHeaderLabels([tr("Results")])

    def clear(self):
        """Clears the tree model and resets the header."""
        self.model.clear()
        self.model.setHorizontalHeaderLabels([tr("Results")])

    def populate_from_results(self, groups: list[tuple[Snapshot, list[SnapshotSearchResult]]]):
        """Show each snapshot's matches by file and line, keeping snapshot identities distinct."""
        self.clear()
        count = sum(len(results) for _, results in groups)
        self.model.setHorizontalHeaderLabels([tr("Results ({count})", count=count)])
        names = Counter(snapshot.name for snapshot, results in groups if results)

        for snapshot, results in groups:
            if not results:
                continue
            name = (
                snapshot.name if names[snapshot.name] == 1 else f"{snapshot.name} [{snapshot.id}]"
            )
            snapshot_item = QStandardItem(f"{name} ({len(results)})")
            snapshot_item.setEditable(False)

            files = {}
            for result in results:
                path = str(result.file_path)
                file_item = files.get(path)
                if file_item is None:
                    file_item = QStandardItem(path)
                    file_item.setEditable(False)
                    file_item.setData(path, RESULT_FILE_PATH_ROLE)
                    files[path] = file_item
                    snapshot_item.appendRow(file_item)

                if result.line_number is not None:
                    text = tr(
                        "Line {number} — {preview}",
                        number=result.line_number,
                        preview=result.line_content or "",
                    )
                    line_item = QStandardItem(text)
                    line_item.setEditable(False)
                    line_item.setData(path, RESULT_FILE_PATH_ROLE)
                    file_item.appendRow(line_item)
            self.model.appendRow(snapshot_item)
