from html import escape
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    FluentStyleSheet,
    PushButton,
    TitleLabel,
)

from snappy.application.i18n import tr
from snappy.core.snap import RetainedOriginal
from snappy.view.common.table import SnappyTableWidget


class UnreadableSnapshotsDialog(QDialog):
    """Show the catalogue paths that could not be loaded and their errors."""

    def __init__(self, issues: tuple[tuple[Path, str], ...], parent: QWidget):
        super().__init__(parent)
        title = tr("Snapshots that could not be loaded")
        self.setWindowTitle(title)
        self.resize(800, 420)
        FluentStyleSheet.DIALOG.apply(self)

        table = SnappyTableWidget(self, column_weights=(1, 1))
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels([tr("Snapshot path"), tr("Reason")])
        table.setRowCount(len(issues))
        table.setTextElideMode(Qt.TextElideMode.ElideNone)
        table.setWordWrap(True)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for row, (path, reason) in enumerate(issues):
            for column, value in enumerate((str(path), reason)):
                item = QTableWidgetItem(value)
                item.setToolTip(f"<qt>{escape(value)}</qt>")
                table.setItem(row, column, item)

        close = PushButton(tr("Close"), self)
        close.clicked.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(TitleLabel(title, self))
        layout.addWidget(table, 1)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)


class RetainedOriginalsDialog(QDialog):
    """Review PylizLib copies preserved after snapshot operations."""

    signal_open_requested = Signal(object)
    signal_delete_requested = Signal(object)
    signal_forget_requested = Signal(object)
    signal_refresh_requested = Signal()

    def __init__(self, records: tuple[RetainedOriginal, ...], parent: QWidget):
        super().__init__(parent)
        title = tr("Retained original copies")
        self.setWindowTitle(title)
        self.resize(1120, 480)
        FluentStyleSheet.DIALOG.apply(self)

        description = "\n".join(
            (
                tr(
                    "These copies were kept after snapshot operations "
                    "so later saves can be reviewed. "
                    "They are never deleted automatically."
                ),
                tr("Stale references can be removed without deleting files."),
            )
        )
        self.description = BodyLabel(description, self)
        self.description.setWordWrap(True)
        self.empty_label = BodyLabel(tr("No retained original copies were found."), self)
        self.table = SnappyTableWidget(self, column_weights=(0.7, 0.8, 0.9, 1.9, 1.9, 1.1))
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            [
                tr("Snapshot"),
                tr("Operation"),
                tr("Status"),
                tr("Current destination:"),
                tr("Retained copy path:"),
                tr("Created:"),
            ]
        )
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.itemSelectionChanged.connect(self._selection_changed)

        self.open_button = PushButton(tr("Open folder"), self)
        self.delete_button = PushButton(tr("Delete retained copy"), self)
        self.forget_button = PushButton(tr("Remove registry reference"), self)
        self.refresh_button = PushButton(tr("Refresh status"), self)
        close_button = PushButton(tr("Close"), self)
        self.open_button.clicked.connect(self._open_selected)
        self.delete_button.clicked.connect(self._delete_selected)
        self.forget_button.clicked.connect(self._forget_selected)
        self.refresh_button.clicked.connect(self.signal_refresh_requested.emit)
        close_button.clicked.connect(self.accept)

        buttons = QHBoxLayout()
        buttons.addWidget(self.open_button)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.forget_button)
        buttons.addWidget(self.refresh_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addWidget(TitleLabel(title, self))
        layout.addWidget(self.description)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.table, 1)
        layout.addLayout(buttons)
        self.set_records(records)

    def set_records(self, records: tuple[RetainedOriginal, ...]):
        """Refresh visible records after a deletion or retry completes."""
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            status = getattr(record, "status", "valid")
            status_label = {
                "valid": tr("Available"),
                "delete_pending": tr("Deletion pending"),
                "missing": tr("Missing"),
                "unavailable": tr("Unavailable"),
                "identity_changed": tr("Identity changed"),
                "conflict": tr("Conflict"),
                "forget_pending": tr("Reference removal pending"),
            }.get(status, tr("Unknown status"))
            values = (
                record.snapshot_id,
                record.operation.replace("_", " ").title(),
                status_label,
                str(record.original_path),
                str(record.retained_path),
                record.created_at,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(f"<qt>{escape(value)}</qt>")
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, record)
                self.table.setItem(row, column, item)
        self.empty_label.setVisible(not records)
        self.table.setVisible(bool(records))
        self._selection_changed()

    def _selected_record(self) -> RetainedOriginal | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _selection_changed(self):
        record = self._selected_record()
        status = getattr(record, "status", "valid") if record is not None else None
        self.open_button.setEnabled(status in {"valid", "delete_pending"})
        self.delete_button.setEnabled(status in {"valid", "delete_pending"})
        self.forget_button.setEnabled(status not in {None, "valid", "delete_pending"})

    def _open_selected(self):
        record = self._selected_record()
        if record is not None and getattr(record, "status", "valid") in {"valid", "delete_pending"}:
            self.signal_open_requested.emit(record)

    def _delete_selected(self):
        record = self._selected_record()
        if record is not None and getattr(record, "status", "valid") in {"valid", "delete_pending"}:
            self.signal_delete_requested.emit(record)

    def _forget_selected(self):
        record = self._selected_record()
        if record is not None and getattr(record, "status", "valid") not in {
            "valid",
            "delete_pending",
        }:
            self.signal_forget_requested.emit(record)
