from snappy.core.mcp.tools.base import McpTool, ToolResult


class GetCatalogueHealthTool(McpTool):
    name = "get_catalogue_health"
    description = "Check catalogue access and unreadable snapshot metadata."
    response_description = "Returns a live check and diagnostics from the last dashboard refresh."
    example = {}

    async def run(self) -> ToolResult:
        return await self.execute(self.reader.get_health)
