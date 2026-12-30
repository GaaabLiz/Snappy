"""Registry shared by the MCP protocol and the dashboard."""

from snappy.core.mcp.tools.base import McpTool
from snappy.core.mcp.tools.compare_snapshot import CompareSnapshotTool
from snappy.core.mcp.tools.get_snapshot import GetSnapshotTool
from snappy.core.mcp.tools.list_snapshot_files import ListSnapshotFilesTool
from snappy.core.mcp.tools.list_snapshots import ListSnapshotsTool
from snappy.core.mcp.tools.search_snapshots import SearchSnapshotsTool

TOOL_TYPES: tuple[type[McpTool], ...] = (
    ListSnapshotsTool,
    GetSnapshotTool,
    ListSnapshotFilesTool,
    SearchSnapshotsTool,
    CompareSnapshotTool,
)
