from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, SnapshotId, ToolResult


class CompareSnapshotToSourceTool(McpTool):
    name = "compare_snapshot_to_source"
    description = "Compare a stored snapshot with its current local source folders."
    response_description = "Returns file change counts, relative paths, scan issues and pagination."
    example = {"snapshot_id": "replace-with-snapshot-id", "limit": 50}

    async def run(
        self, snapshot_id: SnapshotId, offset: Offset = 0, limit: PageLimit = 50
    ) -> ToolResult:
        return await self.execute(
            self.reader.compare_snapshot_to_source, snapshot_id, offset, limit
        )
