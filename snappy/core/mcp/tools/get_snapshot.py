from snappy.core.mcp.tools.base import McpTool, SnapshotId, ToolResult


class GetSnapshotTool(McpTool):
    name = "get_snapshot"
    description = "Read details for a snapshot by ID."
    response_description = "Returns metadata, custom fields and associated folders."
    example = {"snapshot_id": "replace-with-snapshot-id"}

    async def run(self, snapshot_id: SnapshotId) -> ToolResult:
        return await self.execute(self.reader.get_snapshot, snapshot_id)
