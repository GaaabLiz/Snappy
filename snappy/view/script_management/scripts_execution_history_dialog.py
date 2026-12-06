"""Script execution history and filtering."""

from collections.abc import Callable, Sequence

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidgetItem, QWidget
from qfluentwidgets import ComboBox

from snappy.application.i18n import tr
from snappy.view.common.table import SnappyTableWidget


class ExecutionHistoryDialog(FormDialog):
    def __init__(
        self,
        parent: QWidget,
        title: str,
        headers: list[str],
        rows: Sequence[Sequence[str]],
        *,
        groups: Sequence[tuple[str, str]] = (),
        open_row: Callable[[int, QWidget], None] | None = None,
    ):
        super().__init__(title, parent, translate=tr)
        self.widget.setMinimumWidth(min(850, max(530, parent.width() - 50)))
        self._rows = rows
        self._groups = groups
        self._visible_rows: list[int] = []
        self.table = SnappyTableWidget(self, column_weights=(1,) * len(headers))
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setMinimumHeight(285)
        if groups:
            selection = ComboBox(self)
            selection.setAccessibleName(tr("Filter by script"))
            selection.addItem(tr("All scripts"), userData=None)
            for key, name in dict(reversed(groups)).items():
                selection.addItem(name, userData=key)
            selection.currentIndexChanged.connect(lambda _: self._populate(selection.currentData()))
            self.form().addRow(tr("Filter by script"), selection)
        self._populate()
        if open_row is not None:
            self.table.cellDoubleClicked.connect(
                lambda row, _: open_row(self._visible_rows[row], self)
            )
        self.form().addRow(self.table)
        self.yesButton.hide()
        self.cancelButton.setText(tr("Close"))

    def _populate(self, group: str | None = None):
        self._visible_rows = [
            index
            for index in range(len(self._rows))
            if group is None or self._groups[index][0] == group
        ]
        self.table.setRowCount(len(self._visible_rows))
        for row, source_row in enumerate(self._visible_rows):
            for column, value in enumerate(self._rows[source_row]):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.ToolTipRole, value)
                self.table.setItem(row, column, item)
