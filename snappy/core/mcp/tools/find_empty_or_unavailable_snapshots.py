from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, ToolResult


class FindEmptyOrUnavailableSnapshotsTool(McpTool):
    name = "find_empty_or_unavailable_snapshots"
    description = "Find stored snapshots with no files or with inaccessible content."
    response_description = "Returns distinct empty and unavailable statuses, counts and pagination."
    example = {"limit": 50}

    async def run(self, offset: Offset = 0, limit: PageLimit = 50) -> ToolResult:
        return await self.execute(self.reader.find_empty_or_unavailable_snapshots, offset, limit)
