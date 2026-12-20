"""MCP client errors (Phase 4).

Expected failures (server unavailable, unknown tool, invalid arguments) are
raised as these types at the client layer, or — during tool execution —
returned as graceful ToolResult envelopes by the executor, so callers never
have to handle raw transport exceptions.
"""


class MCPClientError(Exception):
    """Base class for expected MCP client failures."""


class MCPConnectionError(MCPClientError):
    """Could not connect to / communicate with the MCP server."""


class UnknownToolError(MCPClientError):
    """The requested tool was not found in dynamic tool discovery."""


class ToolValidationError(MCPClientError):
    """Tool arguments failed client-side validation against the discovered schema."""
