"""Offline tool documentation. Checked against FastMCP by test_mcp.py."""

from typing import Any

TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "list_snapshots": {
        "properties": {
            "offset": {"default": 0, "minimum": 0, "title": "Offset", "type": "integer"},
            "limit": {
                "default": 50,
                "maximum": 200,
                "minimum": 1,
                "title": "Limit",
                "type": "integer",
            },
        },
        "title": "list_snapshotsArguments",
        "type": "object",
    },
    "get_snapshot": {
        "properties": {
            "snapshot_id": {
                "maxLength": 255,
                "minLength": 1,
                "title": "Snapshot Id",
                "type": "string",
            }
        },
        "required": ["snapshot_id"],
        "title": "get_snapshotArguments",
        "type": "object",
    },
    "list_snapshot_files": {
        "properties": {
            "snapshot_id": {
                "maxLength": 255,
                "minLength": 1,
                "title": "Snapshot Id",
                "type": "string",
            },
            "offset": {"default": 0, "minimum": 0, "title": "Offset", "type": "integer"},
            "limit": {
                "default": 50,
                "maximum": 200,
                "minimum": 1,
                "title": "Limit",
                "type": "integer",
            },
        },
        "required": ["snapshot_id"],
        "title": "list_snapshot_filesArguments",
        "type": "object",
    },
    "search_snapshots": {
        "properties": {
            "query": {"maxLength": 2048, "minLength": 1, "title": "Query", "type": "string"},
            "mode": {
                "default": "text",
                "enum": ["text", "regex"],
                "title": "Mode",
                "type": "string",
            },
            "target": {
                "default": "content",
                "enum": ["content", "name"],
                "title": "Target",
                "type": "string",
            },
            "snapshot_ids": {
                "anyOf": [
                    {"items": {"type": "string"}, "maxItems": 100, "type": "array"},
                    {"type": "null"},
                ],
                "default": None,
                "title": "Snapshot Ids",
            },
            "offset": {
                "default": 0,
                "maximum": 10000,
                "minimum": 0,
                "title": "Offset",
                "type": "integer",
            },
            "limit": {
                "default": 50,
                "maximum": 200,
                "minimum": 1,
                "title": "Limit",
                "type": "integer",
            },
        },
        "required": ["query"],
        "title": "search_snapshotsArguments",
        "type": "object",
    },
}
