"""Connect the MCP listener and its request history to the Snappy dashboard."""

from __future__ import annotations

from concurrent.futures import Future
from threading import Lock
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal, Slot

from snappy.application.app import PATH_MCP, AppSettings, app_settings
from snappy.core.mcp import HOST, CatalogueContext, CatalogueReader
from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.catalogue import InstallRequest
from snappy.core.mcp.server import McpHttpServer

if TYPE_CHECKING:
    from snappy.model.dashboard import DashboardModel, SnappyData
from snappy.core.history import ActionCategory, ActionType
from snappy.model.history import log_action


class McpModel(QObject):
    """Bind the active profile to the MCP server and track restarts."""

    server_changed = Signal(str, str)
    _refresh_requested = Signal(object)

    def __init__(self, parent: QObject | None = None, *, install: InstallRequest | None = None):
        super().__init__(parent)
        self._last_info: tuple[str, str] | None = None
        self._reader = CatalogueReader(install, refresh=self._request_refresh)
        self._dashboard: DashboardModel | None = None
        self._can_refresh = lambda: True
        self._refresh_lock = Lock()
        self._refresh_pending: Future[dict] | None = None
        self._closing = False
        self._refresh_requested.connect(self._start_refresh, Qt.ConnectionType.QueuedConnection)
        self._update_search_limit()
        AppSettings.mcp_search_workers.valueChanged.connect(self._update_search_limit)
        self._store = McpStore(PATH_MCP / "requests.sqlite3")
        self._server = McpHttpServer(self._reader, self._store)
        self._port: int | None = None
        self._start_pending = True

    def bind_refresh(self, dashboard: DashboardModel, can_refresh) -> None:
        self._dashboard = dashboard
        self._can_refresh = can_refresh

    def _request_refresh(self) -> dict:
        future: Future[dict] = Future()
        with self._refresh_lock:
            if self._closing:
                raise ValueError("Snappy is closing.")
            if self._refresh_pending is not None:
                raise ValueError("Another MCP refresh is already in progress.")
            self._refresh_pending = future
        try:
            self._refresh_requested.emit(future)
            return future.result()
        finally:
            with self._refresh_lock:
                self._refresh_pending = None

    @Slot(object)
    def _start_refresh(self, future: Future[dict]) -> None:
        if future.done():
            return
        dashboard = self._dashboard
        if dashboard is None:
            future.set_exception(ValueError("Catalogue refresh requires the Snappy dashboard."))
            return
        if dashboard.operation_active or not self._can_refresh():
            future.set_exception(ValueError("Another catalogue operation is running."))
            return

        previous = dashboard.get_cached_data()

        def complete() -> None:
            if future.done():
                return
            current = dashboard.get_cached_data()
            if current is None or current is previous:
                future.set_exception(ValueError("Catalogue refresh did not publish updated data."))
                return
            future.set_result(
                {
                    "status": "refreshed",
                    "snapshot_count": len(current.snapshots),
                    "unreadable_snapshot_count": len(current.unreadable_snapshots),
                    "partial": bool(current.unreadable_snapshots) or current.backups is None,
                }
            )

        dashboard.signal_on_update_complete.connect(
            complete, Qt.ConnectionType.SingleShotConnection
        )
        if not dashboard.update() and not future.done():
            dashboard.signal_on_update_complete.disconnect(complete)
            future.set_exception(ValueError("Catalogue refresh could not start."))

    @Slot()
    def close(self) -> None:
        with self._refresh_lock:
            self._closing = True
            if self._refresh_pending is not None and not self._refresh_pending.done():
                self._refresh_pending.set_exception(ValueError("Snappy closed during refresh."))
        self.stop()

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
