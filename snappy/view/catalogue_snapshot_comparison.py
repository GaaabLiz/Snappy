"""Display the file comparison report prepared by pylizlib."""

from html import escape
from pathlib import Path

from pylizlib.core.os.snap import (
    SnapshotComparisonReport,
    SnapshotDiffStatus,
    SnapshotFileComparison,
    SnapshotModifiedFile,
)
from PySide6.QtCore import QModelIndex, Qt, Signal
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
    MessageBox,
    PlainTextEdit,
    PrimaryPushButton,
    PushButton,
    SegmentedWidget,
    SingleDirectionScrollArea,
    TitleLabel,
)

from snappy.application.i18n import tr
from snappy.view.catalogue_snapshot_file_diff import SnapshotFileDiffDialog
from snappy.view.common.table import SnappyTableWidget


class SnapshotComparisonDialog(QDialog):
    """Review a local snapshot comparison and return the update decision."""

    file_diff_requested = Signal(str, object)

    def __init__(self, report: SnapshotComparisonReport, parent: QWidget, *, snapshot_path: Path):
        super().__init__(parent)
        self.setWindowTitle(tr("Update / Compare"))
        self.resize(900, 600)
        FluentStyleSheet.DIALOG.apply(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        self._modified_files: list[tuple[str, SnapshotModifiedFile]] = []
        self._diff_loading = False

        self._add_summary(layout, report, snapshot_path)
        self._add_warnings(layout, report)
        self._add_change_tabs(layout, report)
        self._add_action_buttons(layout)

        self._modified_table.doubleClicked.connect(self._open_file)
        self._modified_table.itemSelectionChanged.connect(self._refresh_details_button)
        self._tabs.currentItemChanged.connect(self._refresh_details_button)
        self._refresh_details_button()

    def _add_summary(
        self,
        layout: QVBoxLayout,
        report: SnapshotComparisonReport,
        snapshot_path: Path,
    ) -> None:
        name = TitleLabel(report.snapshot_name, self)
        name.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(name)
        margins = layout.contentsMargins()
        summary_width = self.width() - margins.left() - margins.right()
        layout.addWidget(self._comparison_paths(report, snapshot_path, summary_width))

    def _add_warnings(self, layout: QVBoxLayout, report: SnapshotComparisonReport) -> None:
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

    def _add_change_tabs(self, layout: QVBoxLayout, report: SnapshotComparisonReport) -> None:
        layout.addSpacing(12)
        self._tabs = SegmentedWidget(self)
        pages = QStackedWidget(self)
        pages_by_key: dict[str, QWidget] = {}
        for key, label in (
            ("added", tr("Added files")),
            ("modified", tr("Modified files")),
            ("removed", tr("Removed files")),
        ):
            page = QWidget(pages)
            page_layout = QVBoxLayout(page)
            if key == "modified":
                rows = [
                    (folder, entry) for folder in report.associations for entry in folder.modified
                ]
                self._modified_files = [(folder.folder_id, entry) for folder, entry in rows]
                table = self._table(
                    [
                        (
                            str(folder.local_path),
                            entry.relative_path,
                            f"{entry.snapshot_size_bytes} → {entry.local_size_bytes}",
                        )
                        for folder, entry in rows
                    ],
                    page,
                )
                self._modified_table = table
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
            self._tabs.addItem(key, f"{label} ({table.rowCount()})")

        self._tabs.currentItemChanged.connect(lambda key: pages.setCurrentWidget(pages_by_key[key]))
        self._tabs.setCurrentItem("added")
        layout.addWidget(self._tabs)
        layout.addWidget(pages, 1)

    def _add_action_buttons(self, layout: QVBoxLayout) -> None:
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.reject)
        close.setDefault(True)
        close.setFocus()
        self.details_button = PushButton(tr("View file differences"), self)
        self.details_button.setAutoDefault(False)
        self.details_button.clicked.connect(self._open_selected_file)
        self.update_button = PrimaryPushButton(tr("Update with local"), self)
        self.update_button.setAutoDefault(False)
        self.update_button.clicked.connect(self.accept)
        buttons.addWidget(close)
        buttons.addWidget(self.details_button)
        buttons.addWidget(self.update_button)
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

    def _refresh_details_button(self):
        self.details_button.setEnabled(
            not self._diff_loading
            and self._tabs.currentRouteKey() == "modified"
            and self._modified_table.selectionModel().hasSelection()
        )

    def _open_selected_file(self):
        selected = self._modified_table.selectionModel().selectedRows()
        if selected:
            self._open_file(selected[0])

    def _open_file(self, index: QModelIndex):
        if not self._diff_loading and index.isValid():
            folder_id, entry = self._modified_files[index.row()]
            self.file_diff_requested.emit(folder_id, entry)

    def set_file_diff_loading(self, loading: bool):
        self._diff_loading = loading
        self.details_button.setText(
            tr("Loading file differences…") if loading else tr("View file differences")
        )
        self.update_button.setEnabled(not loading)
        self._refresh_details_button()

    def finish_file_diff(self):
        self.set_file_diff_loading(False)

    def show_file_diff(self, comparison: SnapshotFileComparison):
        """Present the aligned rows supplied by pylizlib, or the reason they are unavailable."""
        if not self.isVisible():
            return
        if comparison.status == SnapshotDiffStatus.TEXT:
            self.set_file_diff_loading(True)
            file_dialog = SnapshotFileDiffDialog(
                comparison.relative_path,
                ((row.snapshot_line, row.changed) for row in comparison.rows),
                ((row.local_line, row.changed) for row in comparison.rows),
                self,
                load_incrementally=True,
                delete_on_close=True,
            )
            file_dialog.finished.connect(self.finish_file_diff)
            file_dialog.open()
        else:
            self.show_diff_status(comparison.status)

    def show_diff_status(self, status: SnapshotDiffStatus):
        messages = {
            SnapshotDiffStatus.BINARY: tr("Viewing differences in binary files is not supported."),
            SnapshotDiffStatus.TOO_LARGE: tr("The file is too large for a text preview."),
            SnapshotDiffStatus.ENCODING_ONLY: tr(
                "The decoded text is the same. Only encoding or line endings differ."
            ),
            SnapshotDiffStatus.UNCHANGED: tr("The two file versions now have identical contents."),
        }
        message = messages.get(status, tr("Text preview unavailable for this file."))
        dialog = MessageBox(
            tr("File differences"),
            message,
            self,
        )
        dialog.cancelButton.hide()
        dialog.exec()
