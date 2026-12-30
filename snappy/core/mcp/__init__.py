"""Read-only catalogue access and MCP request accounting."""

from .audit import McpStore as McpStore
from .catalogue import CatalogueContext as CatalogueContext
from .catalogue import CatalogueReader as CatalogueReader

HOST = "127.0.0.1"
