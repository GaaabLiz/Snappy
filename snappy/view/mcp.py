"""Fluent view for the MCP server and its recent tool requests."""

import json
from datetime import datetime

from pylizlib.qtfw.ui import EndpointStatusCard
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    FluentIcon,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    PushButton,
    ScrollArea,
    SegmentedWidget,
    SimpleCardWidget,
    StrongBodyLabel,
    TextEdit,
    ToolButton,
    qconfig,
    setFont,
)

from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.core.mcp.schemas import TOOL_SCHEMAS
from snappy.view.common.frame import SnappyQFrame
from snappy.view.common.table import SnappyTableWidget

SERVER_STATES = {
    "disabled": ("Disabled", AppColor.ERROR),
    "starting": ("Starting…", AppColor.SCRIPT_BLUE),
    "ready": ("Running", AppColor.SUCCESS),
    "failed": ("Server error", AppColor.ERROR),
}

REQUEST_STATES = {
    "running": ("◌", "In progress", AppColor.SCRIPT_BLUE),
    "completed": ("✓", "OK", AppColor.SUCCESS),
    "failed": ("×", "Error", AppColor.ERROR),
    "partial": ("!", "Partial", AppColor.SCRIPT_AMBER),
}

TOOLS = {
    "list_snapshots": (
        "List snapshots in the active catalogue.",
        "Returns snapshot metadata, total count, unreadable IDs and the next offset.",
        {"limit": 50},
    ),
    "get_snapshot": (
        "Read details for a snapshot by ID.",
        "Returns metadata, custom fields and associated folders.",
        {"snapshot_id": "replace-with-snapshot-id"},
    ),
    "list_snapshot_files": (
        "List stored folders and files for a snapshot by ID.",
        "Returns relative paths, types, the total count and the next offset.",
        {"snapshot_id": "replace-with-snapshot-id", "limit": 50},
    ),
    "search_snapshots": (
        "Search file contents or names in stored snapshots.",
        "Returns matches with paths, line numbers and previews, plus pagination and scan issues.",
        {"query": "example", "target": "content"},
    ),
}

PARAMETERS = {
    "offset": "Number of results to skip.",
    "limit": "Maximum number of results to return.",
    "snapshot_id": "ID of the snapshot to read.",
    "query": "Text or regular expression to match.",
    "mode": "Interpret the query as plain text or a regular expression.",
    "target": "Search file contents or names.",
    "snapshot_ids": "Optional snapshot IDs. Omit to search the active catalogue.",
}


class McpToolCard(SimpleCardWidget):
    def __init__(self, tool_name: str, parent):
        super().__init__(parent)
        description, result, arguments = TOOLS[tool_name]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        header = QHBoxLayout()
        icon = IconWidget(FluentIcon.CODE, self)
        icon.setFixedSize(20, 20)
        header.addWidget(icon)
        heading = QVBoxLayout()
        heading.addWidget(StrongBodyLabel(tool_name, self))
        heading.addWidget(CaptionLabel("MCP · tools/call", self))
        header.addLayout(heading, 1)
        toggle = ToolButton(FluentIcon.CHEVRON_DOWN_MED, self)
        toggle.setToolTip(tr("Show details"))
        toggle.setAccessibleName(tr("Show details"))
        toggle.setCheckable(True)
        header.addWidget(toggle)
        layout.addLayout(header)
        summary = BodyLabel(tr(description), self)
        summary.setWordWrap(True)
        layout.addWidget(summary)

        details = QWidget(self)
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(0, 8, 0, 0)
        detail_layout.addWidget(StrongBodyLabel(tr("Parameters"), details))
        schema = TOOL_SCHEMAS[tool_name]
        required = schema.get("required", [])
        for name, spec in schema.get("properties", {}).items():
            parameter = SimpleCardWidget(details)
            fields = QVBoxLayout(parameter)
            fields.setContentsMargins(12, 8, 12, 8)
            field = QHBoxLayout()
            field.addWidget(StrongBodyLabel(name, parameter))
            types = spec.get("anyOf", [spec])
            field.addWidget(
                CaptionLabel(" | ".join(item.get("type", "—") for item in types), parameter)
            )
            field.addStretch()
            field.addWidget(
                CaptionLabel(tr("Required" if name in required else "Optional"), parameter)
            )
            fields.addLayout(field)
            explanation = CaptionLabel(tr(PARAMETERS[name]), parameter)
            explanation.setWordWrap(True)
            fields.addWidget(explanation)
            detail_layout.addWidget(parameter)
        detail_layout.addWidget(StrongBodyLabel(tr("Response"), details))
        response = BodyLabel(tr(result), details)
        response.setWordWrap(True)
        detail_layout.addWidget(response)
        detail_layout.addWidget(StrongBodyLabel("JSON Schema", details))
        editor = TextEdit(details)
        editor.setReadOnly(True)
        editor.setPlainText(json.dumps(schema, indent=2, ensure_ascii=False))
        editor.setFixedHeight(180)
        detail_layout.addWidget(editor)
        request = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
            indent=2,
        )
        copy = PushButton(FluentIcon.COPY, tr("Copy request example"), details)
        copy.clicked.connect(lambda: QApplication.clipboard().setText(request))
        detail_layout.addWidget(copy, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addWidget(details)
        details.hide()

        def set_expanded(expanded):
            details.setVisible(expanded)
            toggle.setIcon(FluentIcon.UP if expanded else FluentIcon.CHEVRON_DOWN_MED)
            text = tr("Hide details" if expanded else "Show details")
            toggle.setToolTip(text)
            toggle.setAccessibleName(text)

        toggle.toggled.connect(set_expanded)


class McpView(SnappyQFrame):
    def __init__(self):
        super().__init__(
            name=tr("MCP"),
            subtitle=tr("Monitor requests to the snapshot MCP server."),
        )
        self.install_label_title()
        self._add_server_card()
        self.tabs = SegmentedWidget(self)
        self.pages = QStackedWidget(self)
        history = QWidget(self)
        history_layout = QVBoxLayout(history)
        history_layout.setContentsMargins(0, 0, 0, 0)
        self.table = SnappyTableWidget(self, column_weights=(0.24, 0.19, 0.26, 0.17, 0.14))
        headers = [tr("Date and time"), tr("Client"), tr("Tool"), tr("Status"), tr("Duration")]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        history_layout.addWidget(self.table, 1)
        footer = QWidget(history)
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(5, 0, 5, 0)
        footer_layout.setSpacing(8)
        self.empty = BodyLabel(tr("No MCP tool requests recorded."), footer)
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        setFont(self.empty, 12)
        footer_layout.addWidget(self.empty, 1)
        self.latest_request_label = BodyLabel("", footer)
        self.latest_request_label.setWordWrap(True)
        self.latest_request_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        setFont(self.latest_request_label, 12)
        self.latest_request_label.setText(tr("Last request received: {datetime}", datetime="—"))
        footer_layout.addWidget(self.latest_request_label)
        history_layout.addWidget(footer)
        scroll = ScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.enableTransparentBackground()
        tools_page = QWidget(scroll)
        tools_page.setObjectName("mcpToolsPage")
        tools_page.setStyleSheet("#mcpToolsPage { background: transparent; }")
        cards = QVBoxLayout(tools_page)
        cards.setContentsMargins(0, 0, 12, 0)
        cards.setSpacing(10)
        for tool in TOOL_SCHEMAS:
            cards.addWidget(McpToolCard(tool, tools_page))
        cards.addStretch()
        scroll.setWidget(tools_page)
        pages = {"history": history, "tools": scroll}
        for key, title in (("history", tr("Request history")), ("tools", tr("Tools"))):
            self.pages.addWidget(pages[key])
            self.tabs.addItem(key, title)
        self.tabs.currentItemChanged.connect(lambda key: self.pages.setCurrentWidget(pages[key]))
        self.tabs.setCurrentItem("history")
        self.master_layout.addWidget(self.tabs)
        self.master_layout.addWidget(self.pages, 1)
        qconfig.themeChangedFinished.connect(self._apply_colors)
        self._rows: list[tuple] = []

    def _add_server_card(self):
        self.server_card = EndpointStatusCard(
            tr("MCP server"),
            tr("HTTP endpoint"),
            self,
            icon_colors=AppColor.MUTED_LABEL.pair(),
            copy_label=tr("Copy endpoint"),
        )
        self.status = self.server_card.status_label
        self.endpoint_label = self.server_card.endpoint_label
        self.server_card.endpoint_copied.connect(self._show_endpoint_copied)
        self.master_layout.addWidget(
            self.server_card,
            alignment=Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
        )

    def _show_endpoint_copied(self, endpoint: str) -> None:
        InfoBar.success(
            title=tr("Endpoint copied"),
            content=tr("Copied to clipboard: {endpoint}", endpoint=endpoint),
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=self,
        )

    def show_server(self, status: str, endpoint: str):
        label, color = SERVER_STATES[status]
        self.server_card.set_status(tr(label), color.pair())
        display_endpoint = endpoint.removeprefix("http://").removeprefix("https://")
        self.server_card.set_endpoint(endpoint, display_endpoint=display_endpoint)

    def _apply_colors(self):
        for index, row in enumerate(self._rows):
            self._color_status(self.table.item(index, 3), row[3])

    @staticmethod
    def _color_status(item, status):
        if status in REQUEST_STATES:
            item.setForeground(REQUEST_STATES[status][2].color())

    def show_requests(self, rows: list[tuple] | None):
        self.empty.setText(
            tr("The MCP request history is unavailable.")
            if rows is None
            else tr("No MCP tool requests recorded.")
        )
        self.empty.setVisible(not rows)
        latest_request = (
            datetime.fromisoformat(rows[0][0]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            if rows
            else "—"
        )
        self.latest_request_label.setText(
            tr("Last request received: {datetime}", datetime=latest_request)
        )
        rows = rows or []
        if rows == self._rows:
            return
        self._rows = rows
        self.table.setRowCount(len(rows))
        for index, (date, client, tool, status, elapsed) in enumerate(rows):
            timestamp = datetime.fromisoformat(date).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            marker, label, _ = REQUEST_STATES.get(status, ("", status, AppColor.MUTED_LABEL))
            status_label = f"{marker}  {tr(label)}" if marker else label
            values = (
                timestamp,
                client,
                tool,
                status_label,
                "—" if elapsed is None else tr("{ms} ms", ms=elapsed),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 3:
                    self._color_status(item, status)
                self.table.setItem(index, column, item)
