"""Connect the MCP listener and its request history to the Snappy dashboard."""

from asyncio import run
from copy import copy
from sqlite3 import Error as DatabaseError

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox

from snappy.application.app import AppSettings, PATH_MCP, app_settings
from snappy.application.i18n import tr
from snappy.domain.data import SnappyData
from snappy.model.history import ActionCategory, ActionType, log_action
from snappy.model.mcp.audit import McpStore
from snappy.model.mcp.catalogue import CatalogueContext, CatalogueReader
from snappy.model.mcp.server import HOST, McpHttpServer, create_protocol
from snappy.view.mcp import McpView


class McpController(QObject):
    def __init__(self, dashboard):
        super().__init__(dashboard)
        self._reader = CatalogueReader()
        self._store = McpStore(PATH_MCP / "requests.sqlite3")
        self._server = McpHttpServer(self._reader, self._store)
        port = app_settings.get(AppSettings.mcp_port)
        self.view = McpView(run(create_protocol(self._reader, self._store, port).list_tools()))
        self._port = None
        self._start_pending = True
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._tick)
        AppSettings.mcp_enabled.valueChanged.connect(self._restart)
        AppSettings.mcp_port.valueChanged.connect(self._restart)
        application = QApplication.instance()
        if application is not None:
            application.aboutToQuit.connect(self._server.stop)

    def start(self):
        self._timer.start()
        self._tick()

    def update_catalogue(self, catalogue, data: SnappyData):
        self._reader.update(
            CatalogueContext(
                catalogue.path_catalogue,
                copy(catalogue.settings),
                copy(catalogue.remote_identity),
                tuple(sorted(data.snapshots, key=lambda snapshot: snapshot.id)),
                tuple(sorted({path.name for path, _ in data.unreadable_snapshots})),
                app_settings.get(AppSettings.search_regex_timeout),
                app_settings.get(AppSettings.search_max_results),
            )
        )

    def clear_catalogue(self):
        self._reader.update(None)

    def _restart(self, _):
        self._start_pending = True
        self._server.stop()
        self._tick()

    def _tick(self):
        enabled = app_settings.get(AppSettings.mcp_enabled)
        port = app_settings.get(AppSettings.mcp_port)
        if enabled and self._start_pending and not self._server.active:
            self._start_pending = False
            try:
                self._server.start(port)
                self._port = port
            except (OSError, RuntimeError) as error:
                self.show_error(tr("Could not start MCP on port {port}.", port=port), error)
        if not enabled:
            status = "disabled"
        elif not self._server.active:
            status = "failed"
        elif self._start_pending or not self._server.ready or self._port != port:
            status = "starting"
        else:
            status = "ready"
        self.view.show_server(status, f"http://{HOST}:{port}/mcp")
        if self.view.isVisible():
            try:
                self.view.show_requests(self._store.requests())
            except (OSError, DatabaseError):
                self.view.show_requests(None)

    def clients(self) -> list[str]:
        try:
            return self._store.clients()
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not open MCP client credentials."), error)
            return []

    def issue_token(self, name: str):
        try:
            token = self._store.issue(name)
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not create an MCP client token."), error)
            return
        log_action(ActionCategory.MCP, ActionType.MCP_CLIENT_TOKEN_ISSUED, name)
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
            self._store.revoke(name)
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not revoke the MCP client token."), error)
            return
        log_action(ActionCategory.MCP, ActionType.MCP_CLIENT_ACCESS_REVOKED, name)

    def clear_request_history(self) -> bool:
        """Clear stored request metadata and immediately refresh the MCP history view."""
        try:
            self._store.clear_requests()
            self.view.show_requests(self._store.requests())
        except (OSError, DatabaseError) as error:
            self.show_error(tr("Could not clear MCP request history."), error)
            return False
        log_action(ActionCategory.MCP, ActionType.MCP_REQUEST_HISTORY_CLEARED)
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
