from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, ToolResult


class ListSnapshotsTool(McpTool):
    name = "list_snapshots"
    description = "List snapshots in the active catalogue. Continue with next_offset."
    response_description = (
        "Returns snapshot metadata, total count, unreadable IDs and the next offset."
    )
    example = {"limit": 50}

    async def run(self, offset: Offset = 0, limit: PageLimit = 50) -> ToolResult:
        return await self.execute(self.reader.list_snapshots, offset, limit)
