"""Build the grouped search preview as a Qt item model."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path

from pylizlib.core.data.text.encoding import EncodingDetector
from pylizlib.core.os.snap import Snapshot, SnapshotSearchResult
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel

from snappy.application.i18n import tr
from snappy.model.search_history import SearchSnapshot

RESULT_FILE_PATH_ROLE = Qt.ItemDataRole.UserRole + 1


def _read_full_lines(path: Path, line_numbers: set[int]) -> dict[int, str]:
    """Read requested original lines for previews bounded by the search engine."""
    if not line_numbers:
        return {}

    decision = EncodingDetector().detect(path, preferred_encoding=None)
    if decision.binary:
        return {}

    def read_lines(encoding: str, errors: str) -> dict[int, str]:
        lines = {}
        with path.open("r", encoding=encoding, errors=errors, newline=None) as stream:
            for number, line in enumerate(stream, 1):
                if number in line_numbers:
                    lines[number] = line.removesuffix("\n")
                    if len(lines) == len(line_numbers):
                        break
        return lines

    strict_encodings = {"utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32"}
    errors = "strict" if decision.encoding in strict_encodings else "replace"
    try:
        return read_lines(decision.encoding, errors)
    except UnicodeDecodeError:
        if decision.encoding in {"utf-8", "utf-8-sig"}:
            return read_lines("cp1252", "replace")
        raise


def _read_truncated_result_lines(
    results: list[SnapshotSearchResult],
) -> dict[tuple[str, int], str]:
    """Recover full lines only when a stored search preview contains truncation markers."""
    requested: defaultdict[Path, set[int]] = defaultdict(set)
    for result in results:
        if result.line_number is not None and "…" in (result.line_content or ""):
            requested[Path(result.file_path)].add(result.line_number)

    full_lines = {}
    for path, line_numbers in requested.items():
        try:
            full_lines.update(
                {
                    (str(path), number): line
                    for number, line in _read_full_lines(path, line_numbers).items()
                }
            )
        except (OSError, UnicodeError, ValueError):
            continue
    return full_lines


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
            full_lines = _read_truncated_result_lines(results)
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
