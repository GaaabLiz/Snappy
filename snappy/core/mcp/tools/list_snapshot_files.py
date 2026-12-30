from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, SnapshotId, ToolResult


class ListSnapshotFilesTool(McpTool):
    name = "list_snapshot_files"
    description = (
        "List stored folders and files for a snapshot by ID. Continue with next_offset. "
        "Start again if the stored snapshot changes between pages."
    )
    response_description = "Returns relative paths, types, the total count and the next offset."
    example = {"snapshot_id": "replace-with-snapshot-id", "limit": 50}

    async def run(
        self, snapshot_id: SnapshotId, offset: Offset = 0, limit: PageLimit = 50
    ) -> ToolResult:
        return await self.execute(self.reader.list_snapshot_files, snapshot_id, offset, limit)
