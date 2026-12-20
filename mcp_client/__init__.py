"""MCP client package (Phase 4): dynamic discovery + tool execution."""

from mcp_client.client import HRMCPClient, MCPClientConfig, SyncMCPClient
from mcp_client.errors import (
    MCPClientError,
    MCPConnectionError,
    ToolValidationError,
    UnknownToolError,
)
from mcp_client.tool_discovery import DiscoveredTool, ToolRegistry, discover_tools
from mcp_client.tool_executor import ToolExecutor, ToolResult

__all__ = [
    "DiscoveredTool",
    "HRMCPClient",
    "MCPClientConfig",
    "MCPClientError",
    "MCPConnectionError",
    "SyncMCPClient",
    "ToolExecutor",
    "ToolRegistry",
    "ToolResult",
    "ToolValidationError",
    "UnknownToolError",
    "discover_tools",
]
