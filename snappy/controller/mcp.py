"""Connect the MCP listener and its request history to the Snappy dashboard."""

from __future__ import annotations

from sqlite3 import Error as DatabaseError
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox

from snappy.application.app import AppSettings
from snappy.application.i18n import tr
from snappy.controller.mcp_installation import InstallHandler, McpInstallation

if TYPE_CHECKING:
    from snappy.model.dashboard import DashboardModel, SnappyData
from snappy.model.mcp import McpModel
from snappy.view.mcp import McpView


class McpController(QObject):
    def __init__(self, dashboard, *, install: InstallHandler | None = None):
        super().__init__(dashboard)
        self._installation = McpInstallation(install, self) if install is not None else None
        self.model = McpModel(
            self, install=self._installation.submit if self._installation is not None else None
        )
        self.view = McpView()
        self.model.server_changed.connect(self.view.show_server)
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._tick)
        AppSettings.mcp_enabled.valueChanged.connect(self._restart)
        AppSettings.mcp_port.valueChanged.connect(self._restart)
        application = QApplication.instance()
        if application is not None:
            application.aboutToQuit.connect(self.model.close)
            if self._installation is not None:
                application.aboutToQuit.connect(self._installation.close)

    def bind_operation_feedback(
        self, dashboard: DashboardModel, *, can_refresh=lambda: True
    ) -> None:
        self.model.bind_refresh(dashboard, can_refresh)
        dashboard.signal_on_update_started.connect(self.model.start_operation)
        dashboard.signal_on_operation_update.connect(self.model.update_operation)
        dashboard.signal_on_update_complete.connect(self.model.finish_operation)

    def start(self):
        self._timer.start()
        self._tick()

    def update_catalogue(self, catalogue, data: SnappyData):
        self.model.update_catalogue(catalogue, data)

    def clear_catalogue(self):
        self.model.clear_catalogue()

    def _restart(self, _):
        self.model.request_restart()
        self._tick()

    def _tick(self):
        try:
            self.model.poll()
        except (OSError, RuntimeError) as error:
            self.show_error(tr("Could not start MCP on port {port}.", port=self.model.port), error)
        if self.view.isVisible():
            try:
                self.view.show_requests(self.model.requests())
            except (OSError, DatabaseError):
                self.view.show_requests(None)

    def clients(self) -> list[str]:
        try:
            return self.model.clients()
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not open MCP client credentials."), error)
            return []

    def issue_token(self, name: str):
        try:
            token = self.model.issue_token(name)
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not create an MCP client token."), error)
            return
        box = MessageBox(
            tr("MCP client token"),
            tr("Save this token in your MCP client. Snappy shows it only once.") + "\n\n" + token,
            self.parent(),
        )
        box.yesButton.setText(tr("Copy token"))
        box.cancelButton.setText(tr("Close"))
        if box.exec():
            QApplication.clipboard().setText(token)

    def revoke_token(self, name: str):
        try:
            self.model.revoke_token(name)
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not revoke the MCP client token."), error)
            return

    def clear_request_history(self) -> bool:
        """Clear stored request metadata and immediately refresh the MCP history view."""
        try:
            self.model.clear_requests()
            self.view.show_requests(self.model.requests())
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not clear MCP request history."), error)
            return False
        return True

    def show_error(self, title: str, error: Exception):
        InfoBar.error(
            title,
            str(error),
            parent=self.parent(),
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=-1,
        )
