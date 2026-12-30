from snappy.core.mcp.tools.base import McpTool, SnapshotId, ToolResult


class InstallSnapshotTool(McpTool):
    name = "install_snapshot"
    description = (
        "Install a snapshot from the active catalogue. Confirm the installation in Snappy."
    )
    response_description = (
        "Returns the snapshot ID and the final installation status after the dashboard operation."
    )
    example = {"snapshot_id": "replace-with-snapshot-id"}
    read_only = False

    async def run(self, snapshot_id: SnapshotId) -> ToolResult:
        return await self.execute(self.reader.install_snapshot, snapshot_id)
