"""Register read-only tools for the authenticated MCP client."""

from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar

from loguru import logger
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from starlette.concurrency import run_in_threadpool

from snappy.core.mcp import HOST
from snappy.core.mcp.audit import McpStore, record_request
from snappy.core.mcp.catalogue import CatalogueReader
from snappy.core.mcp.tools import LEGACY_TOOL_TYPES, TOOL_TYPES
from snappy.core.mcp.tools.base import ToolResult

_client: ContextVar[str] = ContextVar("snappy_mcp_client")


@contextmanager
def client_scope(client: str):
    """Bind the authenticated identity for one request and its worker calls."""
    reset = _client.set(client)
    try:
        yield
    finally:
        _client.reset(reset)


def create_protocol(reader: CatalogueReader, store: McpStore, port: int):
    mcp = FastMCP("Snappy", host=HOST, port=port, stateless_http=True, json_response=True)

    def invoke_sync(tool: str, action: Callable[..., ToolResult], *args) -> ToolResult:
        try:
            return record_request(store, _client.get(), tool, action, *args)
        except ValueError as error:
            raise ToolError(str(error)) from None
        except Exception as error:
            logger.error("MCP tool {} failed ({})", tool, type(error).__name__)
            raise ToolError("The catalogue request failed. Check Snappy and try again.") from None

    async def invoke(tool: str, action: Callable[..., ToolResult], *args) -> ToolResult:
        return await run_in_threadpool(invoke_sync, tool, action, *args)

    for tool_type in (*TOOL_TYPES, *LEGACY_TOOL_TYPES):
        tool = tool_type(reader, invoke)
        mcp.add_tool(
            tool.run,
            name=tool.name,
            description=tool.description,
            structured_output=True,
            annotations=ToolAnnotations(
                readOnlyHint=tool.read_only, destructiveHint=not tool.read_only
            ),
        )

    return mcp
