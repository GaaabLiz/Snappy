from datetime import date
from typing import Annotated

from pydantic import Field

from snappy.core.mcp.metadata import SnapshotMetadataFilters
from snappy.core.mcp.tools.base import McpTool, Offset, PageLimit, ToolResult

MetadataText = Annotated[str, Field(min_length=1, max_length=255)]


class SearchSnapshotMetadataTool(McpTool):
    name = "search_snapshot_metadata"
    description = (
        "Find snapshots by metadata. All supplied filters must match. Continue with next_offset."
    )
    response_description = (
        "Returns matching snapshot metadata, the total count, unreadable IDs and the next offset."
    )
    example = {"platform": "Windows", "tags": ["lavoro"], "modified_from": "2026-12-01"}

    async def run(
        self,
        query: Annotated[
            MetadataText | None,
            Field(description="Substring of ID, name, description, author or tag."),
        ] = None,
        platform: Annotated[
            MetadataText | None, Field(description="Exact originating platform, e.g. Windows.")
        ] = None,
        tags: Annotated[
            Annotated[list[MetadataText], Field(max_length=50)] | None,
            Field(description="Exact tags. Every tag in this list must match."),
        ] = None,
        author: Annotated[
            MetadataText | None, Field(description="Substring of the snapshot author.")
        ] = None,
        created_from: Annotated[
            date | None, Field(description="Earliest creation date, inclusive (YYYY-MM-DD).")
        ] = None,
        created_to: Annotated[
            date | None, Field(description="Latest creation date, inclusive (YYYY-MM-DD).")
        ] = None,
        modified_from: Annotated[
            date | None, Field(description="Earliest metadata edit date, inclusive (YYYY-MM-DD).")
        ] = None,
        modified_to: Annotated[
            date | None, Field(description="Latest metadata edit date, inclusive (YYYY-MM-DD).")
        ] = None,
        offset: Offset = 0,
        limit: PageLimit = 50,
    ) -> ToolResult:
        filters = SnapshotMetadataFilters(
            query=query,
            platform=platform,
            tags=tuple(tags or ()),
            author=author,
            created_from=created_from,
            created_to=created_to,
            modified_from=modified_from,
            modified_to=modified_to,
        )
        return await self.execute(self.reader.search_metadata, filters, offset, limit)
