"""Display the file comparison report prepared by pylizlib."""

from html import escape
from pathlib import Path

from pylizlib.core.os.snap import SnapshotComparisonReport, SnapshotDiffStatus, SnapshotModifiedFile
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    FluentStyleSheet,
    PlainTextEdit,
    PrimaryPushButton,
    PushButton,
    SegmentedWidget,
    SingleDirectionScrollArea,
    TitleLabel,
)

from snappy.application.i18n import tr
from snappy.view.util.table import SnappyTableWidget


class SnapshotComparisonDialog(QDialog):
    def __init__(self, report: SnapshotComparisonReport, parent: QWidget, *, snapshot_path: Path):
        super().__init__(parent)
        title = tr("Update / Compare")
        self.setWindowTitle(title)
        self.resize(900, 600)
        FluentStyleSheet.DIALOG.apply(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        name = TitleLabel(report.snapshot_name, self)
        name.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(name)
        margins = layout.contentsMargins()
        summary_width = self.width() - margins.left() - margins.right()
        layout.addWidget(self._comparison_paths(report, snapshot_path, summary_width))
        errors = [
            f"{folder.local_path}\n{folder.error}" for folder in report.associations if folder.error
        ]
        if errors:
            warning = PlainTextEdit(self)
            warning.setReadOnly(True)
            warning.setMaximumHeight(105)
            warning.setPlainText(
                tr("Some folders could not be compared.") + "\n\n" + "\n\n".join(errors)
            )
            layout.addWidget(warning)

        layout.addSpacing(12)
        tabs = SegmentedWidget(self)
        pages = QStackedWidget(self)
        pages_by_key = {}
        for key, label in (
            ("added", tr("Added files")),
            ("modified", tr("Modified files")),
            ("removed", tr("Removed files")),
        ):
            page = QWidget(pages)
            page_layout = QVBoxLayout(page)
            if key == "modified":
                rows = [
                    (str(folder.local_path), entry)
                    for folder in report.associations
                    for entry in folder.modified
                ]
                table = self._table(
                    [
                        (
                            folder,
                            entry.relative_path,
                            f"{entry.snapshot_size_bytes} → {entry.local_size_bytes}",
                        )
                        for folder, entry in rows
                    ],
                    page,
                )
                diff = PlainTextEdit(page)
                diff.setReadOnly(True)
                diff.setPlaceholderText(tr("Select a modified file to see its differences."))
                modified = [entry for _, entry in rows]
                table.currentCellChanged.connect(
                    lambda row, *_: self._show_diff(diff, modified[row] if row >= 0 else None)
                )
                page_layout.addWidget(table, 1)
                page_layout.addWidget(diff, 1)
            else:
                entries = [
                    (str(folder.local_path), entry.relative_path, str(entry.size_bytes))
                    for folder in report.associations
                    for entry in (folder.added if key == "added" else folder.removed)
                ]
                table = self._table(entries, page)
                page_layout.addWidget(table)
            pages.addWidget(page)
            pages_by_key[key] = page
            tabs.addItem(key, f"{label} ({table.rowCount()})")

        tabs.currentItemChanged.connect(lambda key: pages.setCurrentWidget(pages_by_key[key]))
        tabs.setCurrentItem("added")
        layout.addWidget(tabs)
        layout.addWidget(pages, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.reject)
        close.setDefault(True)
        close.setFocus()
        update = PrimaryPushButton(tr("Update with local"), self)
        update.setAutoDefault(False)
        update.clicked.connect(self.accept)
        buttons.addWidget(close)
        buttons.addWidget(update)
        layout.addLayout(buttons)

    def _comparison_paths(
        self, report: SnapshotComparisonReport, snapshot_path: Path, width: int
    ) -> QWidget:
        description = tr(
            "The changes below show how the local files differ from the stored snapshot."
        )
        local_paths = dict.fromkeys(folder.local_path for folder in report.associations)
        lines = [
            description,
            "",
            *(tr("{path} (local path)", path=path) for path in local_paths),
            tr("{path} (snapshot path)", path=snapshot_path),
        ]

        summary = SingleDirectionScrollArea(self)
        summary.setWidgetResizable(True)
        summary.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        body = BodyLabel("\n".join(lines), summary)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setContentsMargins(0, 0, 14, 0)
        summary.setWidget(body)
        summary.enableTransparentBackground()
        summary.setFixedHeight(min(126, body.heightForWidth(width)))
        return summary

    @staticmethod
    def _table(rows: list[tuple[str, str, str]], parent: QWidget) -> SnappyTableWidget:
        table = SnappyTableWidget(parent, column_weights=(0.40, 0.44, 0.16))
        table.setColumnCount(3)
        table.setHorizontalHeaderLabels(
            [tr("Local folder"), tr("Relative file path"), tr("Size (bytes)")]
        )
        table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(f"<qt>{escape(value)}</qt>")
                table.setItem(row, column, item)
        return table

    @staticmethod
    def _show_diff(widget: PlainTextEdit, entry: SnapshotModifiedFile | None):
        messages = {
            SnapshotDiffStatus.BINARY: tr("Text preview unavailable for this file."),
            SnapshotDiffStatus.TOO_LARGE: tr("The file is too large for a text preview."),
            SnapshotDiffStatus.BUDGET_EXHAUSTED: tr("The report reached its text preview limit."),
            SnapshotDiffStatus.ENCODING_ONLY: tr(
                "The file bytes changed, but the decoded text is the same."
            ),
        }
        widget.setPlainText(
            (entry.text_diff or messages.get(entry.diff_status, "")) if entry else ""
        )
