from snappy.core.search.previews import read_truncated_result_lines

"""Build the grouped search preview as a Qt item model."""

from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel

from snappy.application.i18n import tr
from snappy.core.snap import Snapshot, SnapshotSearchResult
from snappy.model.search.history import SearchSnapshot

RESULT_FILE_PATH_ROLE = Qt.ItemDataRole.UserRole + 1


class SearchResultsTreeModel:
    """Group matches by snapshot, file and line for the result preview."""

    def __init__(self):
        """Initializes the SearchResultsTreeModel."""
        self.model = QStandardItemModel()
        self.model.setHorizontalHeaderLabels([tr("Results")])

    def clear(self):
        """Clears the tree model and resets the header."""
        self.model.clear()
        self.model.setHorizontalHeaderLabels([tr("Results")])

    def populate_from_results(
        self,
        groups: Iterable[tuple[Snapshot | SearchSnapshot, list[SnapshotSearchResult]]],
        *,
        include_empty: bool = False,
    ):
        """Show each snapshot's matches by file and line, keeping snapshot identities distinct."""
        self.clear()
        groups = [(snapshot, results) for snapshot, results in groups if results or include_empty]
        count = sum(len(results) for _, results in groups)
        self.model.setHorizontalHeaderLabels([tr("Results ({count})", count=count)])
        names = Counter(snapshot.name for snapshot, _ in groups)

        for snapshot, results in groups:
            full_lines = read_truncated_result_lines(results)
            name = (
                snapshot.name if names[snapshot.name] == 1 else f"{snapshot.name} [{snapshot.id}]"
            )
            snapshot_item = QStandardItem(f"{name} ({len(results)})")
            snapshot_item.setEditable(False)
            font = snapshot_item.font()
            font.setBold(True)
            snapshot_item.setFont(font)
            name_counts = Counter(
                Path(path).name for path in {result.file_path for result in results}
            )

            files = {}
            for result in results:
                path = str(result.file_path)
                file_item = files.get(path)
                if file_item is None:
                    file_path = Path(path)
                    label = file_path.name
                    if name_counts[label] > 1:
                        label = f"{label}  ·  {file_path.parent.name}"
                    file_item = QStandardItem(label)
                    file_item.setToolTip(path)
                    file_item.setEditable(False)
                    file_item.setData(path, RESULT_FILE_PATH_ROLE)
                    files[path] = file_item
                    snapshot_item.appendRow(file_item)

                if result.line_number is not None:
                    text = tr(
                        "Line {number} — {preview}",
                        number=result.line_number,
                        preview=full_lines.get(
                            (path, result.line_number), result.line_content or ""
                        ),
                    )
                    line_item = QStandardItem(text)
                    line_item.setEditable(False)
                    line_item.setToolTip(text)
                    line_item.setData(path, RESULT_FILE_PATH_ROLE)
                    file_item.appendRow(line_item)
            self.model.appendRow(snapshot_item)
