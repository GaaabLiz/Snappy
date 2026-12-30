from snappy.core.mcp.tools.base import McpTool, SnapshotId, ToolResult


class VerifySnapshotIntegrityTool(McpTool):
    name = "verify_snapshot_integrity"
    description = "Read a stored snapshot and verify its available integrity manifests."
    response_description = "Returns status and the number of associations without a manifest."
    example = {"snapshot_id": "replace-with-snapshot-id"}

    async def run(self, snapshot_id: SnapshotId) -> ToolResult:
        return await self.execute(self.reader.verify_snapshot_integrity, snapshot_id)
