"""MCP server package (Phase 3): exposes HR services as MCP tools.

Exports are lazy so ``python -m mcp_server.server`` doesn't import the
server module twice (runpy warning / duplicate side effects).
"""

__all__ = ["build_server", "create_server", "main"]


def __getattr__(name: str):
    if name in __all__:
        from mcp_server import server

        return getattr(server, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
