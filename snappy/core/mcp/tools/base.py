"""Common execution and offline documentation for Snappy MCP tools."""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from inspect import Parameter, signature
from typing import Annotated, Any, ClassVar, Protocol

from pydantic import Field, create_model

from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.catalogue import CatalogueReader

ToolResult = dict[str, Any]
SnapshotId = Annotated[str, Field(min_length=1, max_length=255, description="Snapshot ID.")]
Offset = Annotated[int, Field(ge=0, description="Number of results to skip.")]
PageLimit = Annotated[int, Field(ge=1, le=200, description="Maximum results to return.")]


class ToolInvoker(Protocol):
    def __call__(
        self, name: str, action: Callable[..., ToolResult], /, *args: Any
    ) -> Awaitable[ToolResult]: ...


class McpTool(ABC):
    name: ClassVar[str]
    description: ClassVar[str]
    response_description: ClassVar[str]
    example: ClassVar[dict[str, Any]]
    read_only: ClassVar[bool] = True

    def __init__(self, reader: CatalogueReader, invoke: ToolInvoker, *, store: McpStore):
        self.reader = reader
        self.store = store
        self._invoke = invoke

    @abstractmethod
    async def run(self, *args: Any, **kwargs: Any) -> ToolResult:
        """Accept validated MCP arguments and dispatch the tool."""

    async def execute(self, action: Callable[..., ToolResult], *args: Any) -> ToolResult:
        return await self._invoke(self.name, action, *args)

    @classmethod
    def input_schema(cls) -> dict[str, Any]:
        """Describe the same typed arguments used by FastMCP without loading its SDK."""
        parameters = signature(cls.run, eval_str=True).parameters
        fields: dict[str, Any] = {
            name: (
                parameter.annotation,
                ... if parameter.default is Parameter.empty else parameter.default,
            )
            for name, parameter in parameters.items()
            if name != "self"
        }
        return create_model(f"{cls.run.__name__}Arguments", **fields).model_json_schema()
