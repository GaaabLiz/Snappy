from typing import Annotated, Literal

from pydantic import Field

from snappy.core.mcp.catalogue import MAX_SEARCH_OFFSET
from snappy.core.mcp.tools.base import McpTool, PageLimit, ToolResult


class SearchSnapshotContentTool(McpTool):
    name = "search_snapshot_content"
    description = (
        "Search stored file contents or names within snapshots. "
        "Omit IDs to search the active catalogue."
    )
    response_description = (
        "Returns matches with paths, line numbers and previews, plus pagination and scan issues."
    )
    example = {"query": "example", "target": "content"}

    async def run(
        self,
        query: Annotated[str, Field(min_length=1, max_length=2048, description="Text to match.")],
        mode: Annotated[
            Literal["text", "regex"], Field(description="Interpretation of query.")
        ] = "text",
        target: Annotated[
            Literal["content", "name"], Field(description="Search file contents or names.")
        ] = "content",
        snapshot_ids: Annotated[
            Annotated[list[str], Field(max_length=100)] | None,
            Field(description="IDs to search. Omit for all snapshots."),
        ] = None,
        offset: Annotated[
            int, Field(ge=0, le=MAX_SEARCH_OFFSET, description="Number of results to skip.")
        ] = 0,
        limit: PageLimit = 50,
    ) -> ToolResult:
        return await self.execute(
            self.reader.search, query, mode, target, snapshot_ids or [], offset, limit
        )


class LegacySearchSnapshotsTool(SearchSnapshotContentTool):
    name = "search_snapshots"
    description = "Compatibility alias for search_snapshot_content. Prefer the new name."
