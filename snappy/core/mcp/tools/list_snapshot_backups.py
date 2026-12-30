from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, SnapshotId, ToolResult


class ListSnapshotBackupsTool(McpTool):
    name = "list_snapshot_backups"
    description = (
        "List backups and exports in the configured backup folder for a snapshot ID. "
        "Continue with next_offset."
    )
    response_description = (
        "Returns archive filenames, backup types, creation dates, export flags and pagination."
    )
    example = {"snapshot_id": "replace-with-snapshot-id", "limit": 50}

    async def run(
        self, snapshot_id: SnapshotId, offset: Offset = 0, limit: PageLimit = 50
    ) -> ToolResult:
        return await self.execute(self.reader.list_snapshot_backups, snapshot_id, offset, limit)
