"""MCP client: connection/session lifecycle (Phase 4).

HRMCPClient spawns the MCP server as a subprocess over stdio (the Phase 3
server: ``python -m mcp_server.server``), initializes a ClientSession, then
offers dynamic tool discovery and tool execution on top of it. It can also
wrap an already-connected session object (used by tests with fakes).

Usage (async — Phase 5 agent):
    async with HRMCPClient() as client:
        tools = await client.discover_tools()
        result = await client.call_tool("get_leave_balance", {"employee_id": "EMP101"})

Usage (sync — Streamlit, Phase 7): SyncMCPClient runs the async client on a
dedicated background event-loop thread so sync UI code can call it directly.

Run standalone to smoke-test discovery + one call:
    python -m mcp_client.client
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

from config.settings import ROOT_DIR, Settings
from mcp_client.errors import MCPClientError, MCPConnectionError
from mcp_client.tool_discovery import ToolRegistry, discover_tools
from mcp_client.tool_executor import DEFAULT_TIMEOUT_SECONDS, ToolExecutor, ToolResult

SERVER_ARGS = ("-m", "mcp_server.server")


@dataclass
class MCPClientConfig:
    """How to launch the MCP server subprocess."""

    command: str = field(default_factory=lambda: sys.executable)
    args: tuple = SERVER_ARGS
    cwd: Path = ROOT_DIR
    env_overrides: dict = field(default_factory=dict)
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_settings(cls, settings: Settings) -> "MCPClientConfig":
        """Launch config that points the server at the settings' DB/policies/actor."""
        return cls(
            env_overrides={
                "DATABASE_PATH": str(settings.database_path),
                "POLICIES_DIR": str(settings.policies_dir),
                "HR_ACTOR_ID": settings.hr_actor_id,
                "HR_ACTOR_ROLE": settings.hr_actor_role,
                "PYTHONPATH": str(ROOT_DIR),
            }
        )

    def server_params(self):
        from mcp.client.stdio import StdioServerParameters

        env = {**os.environ, **self.env_overrides}
        env.setdefault("PYTHONPATH", str(ROOT_DIR))
        return StdioServerParameters(
            command=self.command, args=list(self.args), cwd=str(self.cwd), env=env,
        )


class HRMCPClient:
    """Async MCP client over stdio. Use as an async context manager."""

    def __init__(
        self,
        config: MCPClientConfig | None = None,
        session=None,
        timeout_seconds: float | None = None,
    ):
        self.config = config or MCPClientConfig()
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else self.config.timeout_seconds
        )
        self._injected_session = session
        self.session = session
        self.registry: ToolRegistry | None = None
        self._executor: ToolExecutor | None = None
        self._stack = None  # AsyncExitStack owning the stdio transport

    # -- lifecycle --------------------------------------------------------

    async def __aenter__(self) -> "HRMCPClient":
        await self.connect()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def connect(self) -> "HRMCPClient":
        if self.session is not None:
            return self  # injected session (tests) — assume already initialized
        from contextlib import AsyncExitStack

        from mcp import ClientSession
        from mcp.client.stdio import stdio_client

        self._stack = AsyncExitStack()
        try:
            read, write = await self._stack.enter_async_context(
                stdio_client(self.config.server_params())
            )
            self.session = await self._stack.enter_async_context(
                ClientSession(read, write)
            )
            await self.session.initialize()
        except Exception as exc:
            await self.close()
            raise MCPConnectionError(
                f"Failed to connect to MCP server ({self.config.command} {' '.join(map(str, self.config.args))}): {exc}"
            ) from exc
        return self

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
        if self._injected_session is None:
            self.session = None
        self._executor = None

    @property
    def connected(self) -> bool:
        return self.session is not None

    def _require_session(self):
        if self.session is None:
            raise MCPConnectionError(
                "MCP client is not connected. Use 'async with HRMCPClient()' or call connect()."
            )
        return self.session

    # -- discovery & execution ---------------------------------------------

    async def discover_tools(self, refresh: bool = False) -> ToolRegistry:
        if self.registry is None or refresh:
            self.registry = await discover_tools(self._require_session())
            self._executor = ToolExecutor(
                self.session, self.registry, timeout_seconds=self.timeout_seconds
            )
        return self.registry

    async def list_tool_names(self, refresh: bool = False) -> list[str]:
        return (await self.discover_tools(refresh=refresh)).names

    async def call_tool(self, name: str, arguments: dict | None = None) -> ToolResult:
        if self._executor is None:
            await self.discover_tools()
        assert self._executor is not None
        return await self._executor.execute(name, arguments)


class SyncMCPClient:
    """Blocking facade over HRMCPClient on a background event-loop thread.

    For the (sync) Streamlit UI in Phase 7; the Phase 5 agent may use the
    async client directly. Not thread-safe for concurrent calls by design:
    the underlying session serializes requests anyway.
    """

    def __init__(self, config: MCPClientConfig | None = None, session=None):
        self._client = HRMCPClient(config=config, session=session)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None

    async def _lifecycle(self) -> None:
        """Owns the async client for its whole lifetime in ONE task.

        anyio cancel scopes (used by the stdio transport) must be exited in
        the same task that entered them; entering via one
        run_coroutine_threadsafe call and exiting via another raises
        RuntimeError. So connect ... wait ... close all happen here.
        """
        async with self._client:
            self._ready.set()
            await self._shutdown.wait()

    def __enter__(self) -> "SyncMCPClient":
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()

        async def _start() -> None:
            self._shutdown = asyncio.Event()
            await self._lifecycle()

        self._future = asyncio.run_coroutine_threadsafe(_start(), self._loop)
        if not self._ready.wait(timeout=30):
            if self._future.done() and self._future.exception() is not None:
                raise self._future.exception()
            raise MCPConnectionError("Timed out connecting to MCP server.")
        if self._future.done() and self._future.exception() is not None:
            raise self._future.exception()
        return self

    def __exit__(self, *exc) -> None:
        try:
            if self._loop is not None and getattr(self, "_shutdown", None) is not None:
                self._loop.call_soon_threadsafe(self._shutdown.set)
                self._future.result(timeout=30)
        finally:
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._loop.stop)
            if self._thread is not None:
                self._thread.join(timeout=5)
            self._loop = None
            self._thread = None

    def _run(self, coro):
        if self._loop is None:
            raise MCPConnectionError("SyncMCPClient is not connected.")
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result()

    def discover_tools(self, refresh: bool = False) -> ToolRegistry:
        if self._loop is None:  # avoids creating an un-awaited coroutine
            raise MCPConnectionError("SyncMCPClient is not connected.")
        return self._run(self._client.discover_tools(refresh=refresh))

    @property
    def tool_names(self) -> list[str]:
        return self.discover_tools().names

    def call_tool(self, name: str, arguments: dict | None = None) -> ToolResult:
        if self._loop is None:  # avoids creating an un-awaited coroutine
            raise MCPConnectionError("SyncMCPClient is not connected.")
        return self._run(self._client.call_tool(name, arguments))


async def _demo() -> None:
    async with HRMCPClient() as client:
        registry = await client.discover_tools()
        print(f"Discovered {len(registry)} tools:")
        for tool in registry.all():
            kind = "read-only" if tool.read_only else "WRITE"
            print(f"  [{kind}] {tool.name}: {tool.description}")
        result = await client.call_tool(
            "get_leave_balance", {"employee_id": "EMP101", "leave_type": "Casual Leave"}
        )
        print("get_leave_balance(EMP101, Casual Leave) ->", result.to_dict())


if __name__ == "__main__":
    asyncio.run(_demo())
