"""Offline schemas derived from the registered tool classes."""

from snappy.core.mcp.tools import TOOL_TYPES

TOOL_SCHEMAS = {tool.name: tool.input_schema() for tool in TOOL_TYPES}
