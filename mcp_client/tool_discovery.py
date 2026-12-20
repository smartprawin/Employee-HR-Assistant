"""Dynamic MCP tool discovery (Phase 4).

Discovers whatever tools the connected server exposes — names, descriptions,
input schemas, annotations — with no hardcoded tool list. The resulting
ToolRegistry is the single source the executor and (Phase 5) agent consult.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from mcp.types import Tool

from mcp_client.errors import UnknownToolError


@dataclass(frozen=True)
class DiscoveredTool:
    """One tool as reported by the server at discovery time."""

    name: str
    description: str = ""
    input_schema: dict = field(default_factory=dict)
    annotations: Any = None  # mcp.types.ToolAnnotations | None

    @classmethod
    def from_mcp_tool(cls, tool: Tool) -> "DiscoveredTool":
        return cls(
            name=tool.name,
            description=tool.description or "",
            input_schema=dict(tool.inputSchema or {}),
            annotations=tool.annotations,
        )

    @property
    def read_only(self) -> bool:
        """True only when the server explicitly hints read-only."""
        return bool(self.annotations and self.annotations.readOnlyHint)

    @property
    def is_write(self) -> bool:
        return not self.read_only

    @property
    def required_params(self) -> list[str]:
        return list(self.input_schema.get("required") or [])

    def to_definition(self) -> dict:
        """Agent/tool-calling-friendly definition (no hardcoded mapping)."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "read_only": self.read_only,
        }


class ToolRegistry:
    """Snapshot of discovered tools, keyed by name."""

    def __init__(self, tools: list[DiscoveredTool] | None = None):
        self._tools: dict[str, DiscoveredTool] = {t.name: t for t in (tools or [])}

    @classmethod
    def from_mcp_tools(cls, tools: list[Tool]) -> "ToolRegistry":
        return cls([DiscoveredTool.from_mcp_tool(t) for t in tools])

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    @property
    def names(self) -> list[str]:
        return sorted(self._tools)

    def get(self, name: str) -> DiscoveredTool | None:
        return self._tools.get(name)

    def require(self, name: str) -> DiscoveredTool:
        tool = self.get(name)
        if tool is None:
            known = ", ".join(self.names) or "<none discovered>"
            raise UnknownToolError(f"Unknown tool: {name!r}. Discovered tools: {known}.")
        return tool

    def all(self) -> list[DiscoveredTool]:
        return [self._tools[name] for name in self.names]

    def is_write_tool(self, name: str) -> bool:
        tool = self.get(name)
        return bool(tool and tool.is_write)

    def as_definitions(self) -> list[dict]:
        return [t.to_definition() for t in self.all()]


async def discover_tools(session) -> ToolRegistry:
    """List tools on an initialized MCP session and build a registry."""
    result = await session.list_tools()
    tools = getattr(result, "tools", result)  # ListToolsResult or bare list
    return ToolRegistry.from_mcp_tools(list(tools))
