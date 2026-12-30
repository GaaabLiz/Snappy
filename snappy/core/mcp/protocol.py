"""Register read-only tools for the authenticated MCP client."""

from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Annotated, Any, Literal

from loguru import logger
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from snappy.core.mcp import HOST
from snappy.core.mcp.audit import McpStore, record_request
from snappy.core.mcp.catalogue import MAX_SEARCH_OFFSET, CatalogueReader

_client: ContextVar[str] = ContextVar("snappy_mcp_client")


@contextmanager
def client_scope(client: str):
    """Bind the authenticated identity for one request and its worker calls."""
    reset = _client.set(client)
    try:
        yield
    finally:
        _client.reset(reset)


READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False)


def create_protocol(reader: CatalogueReader, store: McpStore, port: int):
    mcp = FastMCP("Snappy", host=HOST, port=port, stateless_http=True, json_response=True)

    def invoke(tool: str, action: Callable, *args) -> dict[str, Any]:
        try:
            return record_request(store, _client.get(), tool, action, *args)
        except ValueError as error:
            raise ToolError(str(error)) from None
        except Exception as error:
            logger.error("MCP tool {} failed ({})", tool, type(error).__name__)
            raise ToolError("The catalogue request failed. Check Snappy and try again.") from None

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
    async def list_snapshot_files(
        snapshot_id: Annotated[str, Field(min_length=1, max_length=255)],
        offset: Annotated[int, Field(ge=0)] = 0,
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        """List stored folders and files by snapshot ID, using snapshot-relative paths.

        Continue with next_offset. Start again if the stored snapshot changes between pages.
        """
        return await run_in_threadpool(
            invoke, "list_snapshot_files", reader.list_snapshot_files, snapshot_id, offset, limit
        )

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
