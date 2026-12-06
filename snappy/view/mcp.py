"""Fluent view for the MCP server and its recent tool requests."""

from datetime import datetime

from PySide6.QtWidgets import QTableWidgetItem
from qfluentwidgets import BodyLabel

from snappy.application.i18n import tr
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.table import SnappyTableWidget


class McpView(SnappyQFrame):
    def __init__(self):
        super().__init__(name="MCP", subtitle=tr("Monitor requests to the snapshot MCP server."))
        self.install_label_title()
        self.status = BodyLabel(self)
        self.master_layout.addWidget(self.status)
        self.empty = BodyLabel(tr("No MCP tool requests recorded."), self)
        self.master_layout.addWidget(self.empty)
        self.table = SnappyTableWidget(self, column_weights=(0.24, 0.19, 0.26, 0.17, 0.14))
        headers = [tr("Date and time"), tr("Client"), tr("Tool"), tr("Status"), tr("Duration")]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.master_layout.addWidget(self.table, 1)
        self._rows: list[tuple] = []

    def show_requests(self, rows: list[tuple] | None):
        self.empty.setText(
            tr("The MCP request history is unavailable.")
            if rows is None
            else tr("No MCP tool requests recorded.")
        )
        self.empty.setVisible(not rows)
        rows = rows or []
        if rows == self._rows:
            return
        self._rows = rows
        self.table.setRowCount(len(rows))
        for index, (date, client, tool, status, elapsed) in enumerate(rows):
            timestamp = datetime.fromisoformat(date).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            status_label = {
                "running": tr("In progress"),
                "completed": tr("Completed"),
                "failed": tr("Failed"),
                "partial": tr("Partial"),
            }.get(status, status)
            values = (
                timestamp,
                client,
                tool,
                status_label,
                "—" if elapsed is None else f"{elapsed} ms",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(index, column, item)
