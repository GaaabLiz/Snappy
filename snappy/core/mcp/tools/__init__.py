"""Registry shared by the MCP protocol and the dashboard."""

from snappy.core.mcp.tools.base import McpTool
from snappy.core.mcp.tools.compare_snapshot import CompareSnapshotTool
from snappy.core.mcp.tools.compare_snapshot_to_source import CompareSnapshotToSourceTool
from snappy.core.mcp.tools.find_empty_or_unavailable_snapshots import (
    FindEmptyOrUnavailableSnapshotsTool,
)
from snappy.core.mcp.tools.find_missing_sources import FindMissingSourcesTool
from snappy.core.mcp.tools.get_active_operations import GetActiveOperationsTool
from snappy.core.mcp.tools.get_catalogue_health import GetCatalogueHealthTool
from snappy.core.mcp.tools.get_catalogue_summary import GetCatalogueSummaryTool
from snappy.core.mcp.tools.get_mcp_activity import GetMcpActivityTool
from snappy.core.mcp.tools.get_snapshot import GetSnapshotTool
from snappy.core.mcp.tools.install_snapshot import InstallSnapshotTool
from snappy.core.mcp.tools.list_snapshot_backups import ListSnapshotBackupsTool
from snappy.core.mcp.tools.list_snapshot_files import ListSnapshotFilesTool
from snappy.core.mcp.tools.list_snapshots import ListSnapshotsTool
from snappy.core.mcp.tools.list_tags import ListTagsTool
from snappy.core.mcp.tools.refresh_catalogue import RefreshCatalogueTool
from snappy.core.mcp.tools.search_snapshot_content import SearchSnapshotContentTool
from snappy.core.mcp.tools.search_snapshot_metadata import SearchSnapshotMetadataTool
from snappy.core.mcp.tools.verify_snapshot_integrity import VerifySnapshotIntegrityTool

TOOL_TYPES: tuple[type[McpTool], ...] = (
    ListSnapshotsTool,
    ListTagsTool,
    GetCatalogueSummaryTool,
    GetCatalogueHealthTool,
    GetMcpActivityTool,
    GetActiveOperationsTool,
    RefreshCatalogueTool,
    GetSnapshotTool,
    ListSnapshotFilesTool,
    ListSnapshotBackupsTool,
    SearchSnapshotContentTool,
    SearchSnapshotMetadataTool,
    CompareSnapshotTool,
    CompareSnapshotToSourceTool,
    InstallSnapshotTool,
    VerifySnapshotIntegrityTool,
    FindMissingSourcesTool,
    FindEmptyOrUnavailableSnapshotsTool,
)
