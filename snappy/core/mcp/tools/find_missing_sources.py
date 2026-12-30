from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, SnapshotId, ToolResult


class FindMissingSourcesTool(McpTool):
    name = "find_missing_sources"
    description = "Check access to original or mapped snapshot folders on this computer."
    response_description = "Returns source folder issues, checked count and pagination."
    example = {"limit": 50}

    async def run(
        self, snapshot_id: SnapshotId | None = None, offset: Offset = 0, limit: PageLimit = 50
    ) -> ToolResult:
        return await self.execute(self.reader.find_missing_sources, snapshot_id, offset, limit)
