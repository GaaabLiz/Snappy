from snappy.core.mcp.tools.base import McpTool, ToolResult


class GetActiveOperationsTool(McpTool):
    name = "get_active_operations"
    description = "Show current dashboard catalogue work, including synchronization."
    response_description = "Returns descriptions, start times, phases and available progress."
    example = {}

    async def run(self) -> ToolResult:
        return await self.execute(self.reader.get_active_operations)
