"""Connect the MCP listener and its request history to the Snappy dashboard."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal, Slot

from snappy.application.app import PATH_MCP, AppSettings, app_settings
from snappy.core.mcp import HOST, CatalogueContext, CatalogueReader
from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.catalogue import InstallRequest
from snappy.core.mcp.server import McpHttpServer

if TYPE_CHECKING:
    from snappy.model.dashboard import SnappyData
from snappy.core.history import ActionCategory, ActionType
from snappy.model.history import log_action


class McpModel(QObject):
    """Bind the active profile to the MCP server and track restarts."""

    server_changed = Signal(str, str)

    def __init__(self, parent: QObject | None = None, *, install: InstallRequest | None = None):
        super().__init__(parent)
        self._last_info: tuple[str, str] | None = None
        self._reader = CatalogueReader(install)
        self._update_search_limit()
        AppSettings.mcp_search_workers.valueChanged.connect(self._update_search_limit)
        self._store = McpStore(PATH_MCP / "requests.sqlite3")
        self._server = McpHttpServer(self._reader, self._store)
        self._port: int | None = None
        self._start_pending = True

    @property
    def port(self) -> int:
        return app_settings.get(AppSettings.mcp_port)

    def _update_search_limit(self):
        self._reader.set_search_limit(app_settings.get(AppSettings.mcp_search_workers))

    @Slot(str)
    def start_operation(self, description: str) -> None:
        self._reader.start_operation(description)

    @Slot(object)
    def update_operation(self, update) -> None:
        self._reader.update_operation(update)

    @Slot()
    def finish_operation(self) -> None:
        self._reader.finish_operation()

    def update_catalogue(self, catalogue, data: SnappyData):
        self._reader.update(
            CatalogueContext.capture(
                catalogue,
                data.snapshots,
                (path for path, _ in data.unreadable_snapshots),
                regex_timeout=app_settings.get(AppSettings.search_regex_timeout),
                max_results=app_settings.get(AppSettings.search_max_results),
                backups=data.backups,
            )
        )

    def clear_catalogue(self):
        self._reader.update(None)

    def stop(self):
        self._server.stop()

    def request_restart(self):
        self._start_pending = True
        self.stop()

    def poll(self) -> None:
        try:
            self._start_if_pending()
        finally:
            info = self.server_info()
            if info != self._last_info:
                self._last_info = info
                self.server_changed.emit(*info)

    def _start_if_pending(self) -> None:
        if (
            app_settings.get(AppSettings.mcp_enabled)
            and self._start_pending
            and not self._server.active
        ):
            self._start_pending = False
            port = self.port
            self._server.start(port)
            self._port = port

    def server_info(self) -> tuple[str, str]:
        port = self.port
        enabled = app_settings.get(AppSettings.mcp_enabled)
        if not enabled:
            status = "disabled"
        elif not self._server.active:
            status = "failed"
        elif self._start_pending or not self._server.ready or self._port != port:
            status = "starting"
        else:
            status = "ready"
        return status, f"http://{HOST}:{port}/mcp"

    def requests(self) -> list[tuple]:
        return self._store.requests()

    def clients(self) -> list[str]:
        return self._store.clients()

    def issue_token(self, name: str) -> str:
        token = self._store.issue(name)
        log_action(ActionCategory.MCP, ActionType.MCP_CLIENT_TOKEN_ISSUED, name)
        return token

    def revoke_token(self, name: str):
        self._store.revoke(name)
        log_action(ActionCategory.MCP, ActionType.MCP_CLIENT_ACCESS_REVOKED, name)

    def clear_requests(self):
        self._store.clear_requests()
        log_action(ActionCategory.MCP, ActionType.MCP_REQUEST_HISTORY_CLEARED)
