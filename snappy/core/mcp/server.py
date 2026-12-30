"""Authenticated Streamable HTTP transport for the local MCP server."""

from os import name as os_name
from socket import AF_INET, SO_REUSEADDR, SOCK_STREAM, SOL_SOCKET, socket
from threading import Event, Thread
from typing import TYPE_CHECKING

from snappy.core.mcp import HOST
from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.catalogue import CatalogueReader

if TYPE_CHECKING:
    import uvicorn


def create_app(reader: CatalogueReader, store: McpStore, port: int):
    from starlette.concurrency import run_in_threadpool
    from starlette.datastructures import Headers
    from starlette.responses import JSONResponse

    from snappy.core.mcp.protocol import client_scope, create_protocol

    app = create_protocol(reader, store, port).streamable_http_app()

    async def authenticated(scope, receive, send):
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        scheme, _, credential = headers.get("authorization", "").partition(" ")
        client = (
            await run_in_threadpool(store.authenticate, credential)
            if scheme.lower() == "bearer" and 0 < len(credential) <= 128
            else None
        )
        if client is None:
            response = JSONResponse(
                {"error": "Valid client token required"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        with client_scope(client):
            await app(scope, receive, send)

    return authenticated


class McpHttpServer:
    def __init__(self, reader: CatalogueReader, store: McpStore):
        self._reader = reader
        self._store = store
        self._server: uvicorn.Server | None = None
        self._worker: Thread | None = None
        self._stop = Event()

    @property
    def active(self) -> bool:
        return bool(self._worker and self._worker.is_alive())

    @property
    def ready(self) -> bool:
        server = self._server
        return bool(self.active and server and server.started and not self._stop.is_set())

    def start(self, port: int):
        if self.active:
            raise RuntimeError("The MCP listener is still running.")
        self._stop.clear()
        listener = socket(AF_INET, SOCK_STREAM)
        try:
            if os_name != "nt":
                listener.setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)
            # Reserve the port here so a bind failure can be surfaced in Settings.
            listener.bind((HOST, port))
            self._worker = Thread(
                target=self._serve, args=(port, listener), name="snappy-mcp", daemon=True
            )
            self._worker.start()
        except BaseException:
            listener.close()
            raise

    def _serve(self, port: int, listener: socket):
        # Keep the first SDK import and schema generation off the GUI thread.
        with listener:
            try:
                import uvicorn

                if self._stop.is_set():
                    return
                config = uvicorn.Config(
                    create_app(self._reader, self._store, port),
                    host=HOST,
                    port=port,
                    proxy_headers=False,
                    access_log=False,
                    log_config=None,
                    ws="none",
                    timeout_graceful_shutdown=2,
                )
                server = uvicorn.Server(config)
                self._server = server
                if not self._stop.is_set():
                    server.run(sockets=[listener])
            finally:
                self._server = None

    def stop(self):
        self._stop.set()
        server = self._server
        if server is not None:
            server.should_exit = True
