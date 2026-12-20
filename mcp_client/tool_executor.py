"""MCP tool execution (Phase 4): invocation, result parsing, error handling.

The executor validates calls against the dynamically discovered schemas
before touching the server (unknown tool / missing required argument), then
normalizes whatever the server returns into a ToolResult:

- structuredContent (our server's {"success": ...} envelope) is used as-is;
- otherwise JSON text content is parsed;
- otherwise plain text is wrapped as {"text": ...}.

Server-side failures reported inside the envelope (success=False) and
transport failures surfacing as protocol errors (isError / exceptions /
timeouts) both become ToolResult(success=False, ...) — execution never
raises for expected failures, so the agent/UI can present them gracefully.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from mcp_client.tool_discovery import ToolRegistry

DEFAULT_TIMEOUT_SECONDS = 30.0


@dataclass
class ToolResult:
    tool_name: str
    success: bool
    data: dict | None = None
    error: str | None = None
    error_type: str | None = None
    is_transport_error: bool = False
    raw: Any = field(default=None, repr=False)

    def to_dict(self) -> dict:
        out: dict[str, Any] = {"success": self.success, "tool": self.tool_name}
        if self.data is not None:
            out.update(self.data)
        if self.error is not None:
            out["error"] = self.error
        if self.error_type is not None:
            out["error_type"] = self.error_type
        return out


class ToolExecutor:
    """Executes discovered tools over an MCP client session."""

    def __init__(
        self,
        session,
        registry: ToolRegistry,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ):
        self.session = session
        self.registry = registry
        self.timeout_seconds = timeout_seconds

    # -- validation -------------------------------------------------------

    def validate(self, name: str, arguments: dict | None) -> str | None:
        """Return an error message if the call is invalid, else None.

        Purely client-side against the discovered schema; nothing is sent
        to the server for invalid calls.
        """
        tool = self.registry.get(name)
        if tool is None:
            known = ", ".join(self.registry.names) or "<none discovered>"
            return f"Unknown tool: {name!r}. Discovered tools: {known}."
        args = arguments or {}
        missing = [p for p in tool.required_params if args.get(p) is None]
        if missing:
            return f"Missing required argument(s) for {name!r}: {', '.join(missing)}."
        return None

    # -- execution --------------------------------------------------------

    async def execute(self, name: str, arguments: dict | None = None) -> ToolResult:
        error = self.validate(name, arguments)
        if error is not None:
            return ToolResult(
                tool_name=name, success=False, error=error,
                error_type="ToolValidationError",
            )
        try:
            result = await asyncio.wait_for(
                self.session.call_tool(name, arguments or {}),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            return ToolResult(
                tool_name=name, success=False, is_transport_error=True,
                error=f"Tool {name!r} timed out after {self.timeout_seconds:.1f}s.",
                error_type="TimeoutError",
            )
        except Exception as exc:  # transport/protocol failure (e.g. server down)
            return ToolResult(
                tool_name=name, success=False, is_transport_error=True,
                error=str(exc) or type(exc).__name__,
                error_type=type(exc).__name__,
            )
        return self._parse_result(name, result)

    def _parse_result(self, name: str, result) -> ToolResult:
        structured = getattr(result, "structuredContent", None)
        is_error = bool(getattr(result, "isError", False))

        data: dict | None = None
        if isinstance(structured, dict):
            data = structured
        else:
            text = self._first_text(result)
            if text is not None:
                try:
                    parsed = json.loads(text)
                    data = parsed if isinstance(parsed, dict) else {"result": parsed}
                except (json.JSONDecodeError, TypeError):
                    data = {"text": text}

        if is_error:
            message = None
            if data:
                message = data.get("error") or self._first_text(result)
            return ToolResult(
                tool_name=name, success=False, is_transport_error=True, data=data,
                error=message or f"Tool {name!r} failed.",
                error_type=(data or {}).get("error_type", "ToolError"),
                raw=result,
            )

        if data is not None and "success" in data:
            success = bool(data["success"])
            return ToolResult(
                tool_name=name, success=success, data=data,
                error=None if success else data.get("error"),
                error_type=None if success else data.get("error_type"),
                raw=result,
            )

        return ToolResult(tool_name=name, success=True, data=data, raw=result)

    @staticmethod
    def _first_text(result) -> str | None:
        content = getattr(result, "content", None) or []
        for block in content:
            text = getattr(block, "text", None)
            if isinstance(text, str):
                return text
        return None
