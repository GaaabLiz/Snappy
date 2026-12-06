"""Authenticated Streamable HTTP transport and the three Snappy MCP tools."""

from collections.abc import Callable
from contextvars import ContextVar
from os import name as os_name
from socket import AF_INET, SO_REUSEADDR, SOCK_STREAM, SOL_SOCKET, socket
from threading import Thread
from time import monotonic
from typing import Annotated, Any, Literal

import uvicorn
from loguru import logger
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from snappy.model.mcp.audit import McpStore
from snappy.model.mcp.catalogue import MAX_SEARCH_OFFSET, CatalogueReader

HOST = "127.0.0.1"
_client = ContextVar("snappy_mcp_client")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False)


def create_protocol(reader: CatalogueReader, store: McpStore, port: int):
    mcp = FastMCP("Snappy", host=HOST, port=port, stateless_http=True, json_response=True)

    def invoke(tool: str, action: Callable, *args) -> dict[str, Any]:
        started = monotonic()
        identifier = store.start(_client.get(), tool)
        status = "failed"
        try:
            result = action(*args)
            status = "partial" if result.get("partial") else "completed"
            return result
        except ValueError as error:
            raise ToolError(str(error)) from None
        except Exception as error:
            logger.error("MCP tool {} failed ({})", tool, type(error).__name__)
            raise ToolError("The catalogue request failed. Check Snappy and try again.") from None
        finally:
            store.finish(identifier, status, round((monotonic() - started) * 1000))

    @mcp.tool(structured_output=True, annotations=READ_ONLY)
    async def list_snapshots(
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        """List snapshot metadata in Snappy's active catalogue. Continue with next_offset."""
        return await run_in_threadpool(
            invoke, "list_snapshots", reader.list_snapshots, offset, limit
        )

    @mcp.tool(structured_output=True, annotations=READ_ONLY)
    async def get_snapshot(
        snapshot_id: Annotated[str, Field(min_length=1, max_length=255)],
    ) -> dict[str, Any]:
        """Get a snapshot's metadata, associated folders and custom fields by ID."""
        return await run_in_threadpool(invoke, "get_snapshot", reader.get_snapshot, snapshot_id)

    @mcp.tool(structured_output=True, annotations=READ_ONLY)
    async def search_snapshots(
        query: Annotated[str, Field(min_length=1, max_length=2048)],
        mode: Literal["text", "regex"] = "text",
        target: Literal["content", "name"] = "content",
        snapshot_ids: Annotated[list[str], Field(max_length=100)] | None = None,
        offset: Annotated[int, Field(ge=0, le=MAX_SEARCH_OFFSET)] = 0,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        """Search stored snapshot contents or names. Omit IDs to search the active catalogue."""
        return await run_in_threadpool(
            invoke,
            "search_snapshots",
            reader.search,
            query,
            mode,
            target,
            snapshot_ids or [],
            offset,
            limit,
        )

    return mcp


def create_app(reader: CatalogueReader, store: McpStore, port: int):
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
        reset = _client.set(client)
        try:
            await app(scope, receive, send)
        finally:
            _client.reset(reset)

    return authenticated


class McpHttpServer:
    def __init__(self, reader: CatalogueReader, store: McpStore):
        self._reader = reader
        self._store = store
        self._server: uvicorn.Server | None = None
        self._worker: Thread | None = None

    @property
    def active(self) -> bool:
        return bool(self._worker and self._worker.is_alive())

    @property
    def ready(self) -> bool:
        return bool(self.active and self._server and self._server.started)

    def start(self, port: int):
        if self.active:
            raise RuntimeError("The MCP listener is still running.")
        config = uvicorn.Config(
            create_app(self._reader, self._store, port),
            host=HOST,
            port=port,
            proxy_headers=False,
            access_log=False,
            log_config=None,
            timeout_graceful_shutdown=2,
        )
        listener = socket(AF_INET, SOCK_STREAM)
        try:
            if os_name != "nt":
                listener.setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)
            # Reserve the port here so a bind failure can be surfaced in Settings.
            listener.bind((HOST, port))
            self._server = uvicorn.Server(config)
            self._worker = Thread(
                target=self._serve, args=(self._server, listener), name="snappy-mcp", daemon=True
            )
            self._worker.start()
        except BaseException:
            listener.close()
            raise

    @staticmethod
    def _serve(server: uvicorn.Server, listener: socket):
        with listener:
            server.run(sockets=[listener])

    def stop(self):
        if self._server:
            self._server.should_exit = True
