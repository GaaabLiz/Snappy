from typing import Annotated

from pydantic import Field

from snappy.core.mcp.tools.base import McpTool, ToolResult


class GetCatalogueSummaryTool(McpTool):
    name = "get_catalogue_summary"
    description = "Summarize snapshot counts, tag usage and recent backups from the dashboard."
    response_description = (
        "Returns the snapshot count, most-used tags, backup count and newest backup filenames."
    )
    example = {"tag_limit": 10, "backup_limit": 5}

    async def run(
        self,
        tag_limit: Annotated[
            int, Field(ge=0, le=100, description="Maximum number of ranked tags to return.")
        ] = 10,
        backup_limit: Annotated[
            int, Field(ge=0, le=100, description="Maximum number of recent backups to return.")
        ] = 5,
    ) -> ToolResult:
        return await self.execute(self.reader.get_summary, tag_limit, backup_limit)
