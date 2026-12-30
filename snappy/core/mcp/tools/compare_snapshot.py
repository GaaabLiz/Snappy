from typing import Annotated

from pydantic import Field

from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, ToolResult

BackupName = Annotated[
    str, Field(min_length=1, max_length=255, description="Archive filename in the backup folder.")
]


class CompareSnapshotTool(McpTool):
    name = "compare_snapshot"
    description = (
        "Compare two Snappy ZIP backups in the configured backup folder, from before to after. "
        "Continue with next_offset."
    )
    response_description = (
        "Returns added, removed and modified files, counts and optional unified text diffs."
    )
    example = {"before_backup": "before.zip", "after_backup": "after.zip"}

    async def run(
        self,
        before_backup: BackupName,
        after_backup: BackupName,
        include_diff: Annotated[
            bool, Field(description="Include a unified text diff for changed files on this page.")
        ] = False,
        offset: Offset = 0,
        limit: PageLimit = 50,
    ) -> ToolResult:
        return await self.execute(
            self.reader.compare_snapshot, before_backup, after_backup, include_diff, offset, limit
        )
