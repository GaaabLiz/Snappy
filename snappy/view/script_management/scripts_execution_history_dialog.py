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
        table = SnappyTableWidget(self, column_weights=(1,) * len(headers))
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setMinimumHeight(285)
        visible_rows = []

        def populate(group=None):
            visible_rows[:] = [
                i for i in range(len(rows)) if group is None or groups[i][0] == group
            ]
            table.setRowCount(len(visible_rows))
            for row, source_row in enumerate(visible_rows):
                for column, value in enumerate(rows[source_row]):
                    item = QTableWidgetItem(value)
                    item.setData(Qt.ItemDataRole.ToolTipRole, value)
                    table.setItem(row, column, item)

        if groups:
            selection = ComboBox(self)
            selection.setAccessibleName(tr("Filter by script"))
            selection.addItem(tr("All scripts"), userData=None)
            for key, name in dict(reversed(groups)).items():
                selection.addItem(name, userData=key)
            selection.currentIndexChanged.connect(lambda _: populate(selection.currentData()))
            self.form().addRow(tr("Filter by script"), selection)
        populate()
        if open_row is not None:
            table.cellDoubleClicked.connect(lambda row, _: open_row(visible_rows[row], self))
        self.form().addRow(table)
        self.yesButton.hide()
        self.cancelButton.setText(tr("Close"))
