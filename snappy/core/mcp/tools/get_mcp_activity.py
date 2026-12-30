from collections import Counter

from snappy.core.mcp.tools.base import McpTool, PageLimit, ToolResult


class GetMcpActivityTool(McpTool):
    name = "get_mcp_activity"
    description = "Summarize recently used MCP tools from the recorded request history."
    response_description = (
        "Returns counts by tool and recent request timestamps, outcomes and durations."
    )
    example = {"limit": 20}

    async def run(self, limit: PageLimit = 20) -> ToolResult:
        return await self.execute(self._summarize, limit)

    def _summarize(self, limit: int) -> ToolResult:
        rows = self.store.activity_rows()
        return {
            "total_requests": len(rows),
            "requests_by_tool": dict(Counter(row[2] for row in rows).most_common()),
            "recent_requests": [
                {"timestamp": date, "tool": tool, "status": status, "elapsed_ms": elapsed}
                for date, _, tool, status, elapsed in rows[:limit]
            ],
        }
