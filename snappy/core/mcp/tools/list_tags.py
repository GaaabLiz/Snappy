from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, ToolResult


class ListTagsTool(McpTool):
    name = "list_tags"
    description = "List tags by associated snapshot count. Continue with next_offset."
    response_description = "Returns tag counts, pagination and any unreadable snapshot IDs."
    example = {"limit": 50}

    async def run(self, offset: Offset = 0, limit: PageLimit = 50) -> ToolResult:
        return await self.execute(self.reader.list_tags, offset, limit)
