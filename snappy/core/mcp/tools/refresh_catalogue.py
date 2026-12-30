from snappy.core.mcp.tools.base import McpTool, ToolResult


class RefreshCatalogueTool(McpTool):
    name = "refresh_catalogue"
    description = "Refresh the active catalogue in the dashboard before querying its metadata."
    response_description = "Returns when updated catalogue data is published."
    example = {}

    async def run(self) -> ToolResult:
        return await self.execute(self.reader.refresh_catalogue)
