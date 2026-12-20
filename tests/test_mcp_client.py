"""MCP client tests (Phase 4): dynamic discovery + execution.

Most tests use a FakeSession duck-typed like mcp.ClientSession (real MCP
types) so behavior is verified without a subprocess; one integration test
spawns the real Phase 3 server over stdio through HRMCPClient.
"""

import asyncio
import json

import pytest
from mcp.types import (
    CallToolResult,
    ListToolsResult,
    TextContent,
    Tool,
    ToolAnnotations,
)

from config.settings import ROOT_DIR, Settings
from database.connection import init_db
from database.seed_data import seed
from mcp_client import (
    HRMCPClient,
    MCPClientConfig,
    MCPConnectionError,
    SyncMCPClient,
    ToolExecutor,
)
from mcp_client.tool_discovery import ToolRegistry, discover_tools


def _tool(name, *, read_only=True, required=("employee_id",), description=None):
    props = {p: {"type": "string"} for p in required}
    return Tool(
        name=name,
        description=description or f"Tool {name}",
        inputSchema={"type": "object", "properties": props, "required": list(required)},
        annotations=ToolAnnotations(readOnlyHint=read_only, openWorldHint=False),
    )


class FakeSession:
    """Duck-typed ClientSession: records calls, returns canned results."""

    def __init__(self, tools, *, results=None, error=None, delay=0.0):
        self._tools = tools
        self.results = results or {}
        self.error = error
        self.delay = delay
        self.calls: list[tuple[str, dict]] = []
        self.closed = False

    async def initialize(self):
        return None

    async def list_tools(self):
        return ListToolsResult(tools=self._tools)

    async def call_tool(self, name, arguments=None):
        self.calls.append((name, arguments or {}))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        if name in self.results:
            return self.results[name]
        payload = {"success": True, "echo": arguments}
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(payload))],
            structuredContent=payload,
            isError=False,
        )


def _registry(*tools):
    return ToolRegistry.from_mcp_tools(list(tools))


# -- discovery -------------------------------------------------------------

def test_discovery_is_dynamic_not_hardcoded():
    # Arbitrary tool names prove nothing is hardcoded.
    session = FakeSession([_tool("custom_tool_xyz"), _tool("another_one", read_only=False)])
    registry = asyncio.run(discover_tools(session))
    assert registry.names == ["another_one", "custom_tool_xyz"]
    assert registry.get("custom_tool_xyz").read_only is True
    assert registry.get("another_one").is_write is True
    assert registry.is_write_tool("another_one") is True
    defs = {d["name"]: d for d in registry.as_definitions()}
    assert defs["custom_tool_xyz"]["input_schema"]["required"] == ["employee_id"]


def test_registry_require_unknown_tool():
    registry = _registry(_tool("a_tool"))
    with pytest.raises(Exception) as excinfo:
        registry.require("missing_tool")
    assert "missing_tool" in str(excinfo.value)


# -- executor --------------------------------------------------------------

def test_executor_success_structured_content():
    payload = {"success": True, "available_leave": 8}
    session = FakeSession(
        [_tool("get_leave_balance")],
        results={"get_leave_balance": CallToolResult(
            content=[TextContent(type="text", text=json.dumps(payload))],
            structuredContent=payload, isError=False)},
    )
    result = asyncio.run(ToolExecutor(session, _registry(_tool("get_leave_balance")))
                         .execute("get_leave_balance", {"employee_id": "EMP101"}))
    assert result.success is True
    assert result.data == payload
    assert session.calls == [("get_leave_balance", {"employee_id": "EMP101"})]


def test_executor_parses_json_text_without_structured_content():
    payload = {"success": True, "name": "Bob Verma"}
    session = FakeSession(
        [_tool("get_employee_details")],
        results={"get_employee_details": CallToolResult(
            content=[TextContent(type="text", text=json.dumps(payload))], isError=False)},
    )
    result = asyncio.run(ToolExecutor(session, _registry(_tool("get_employee_details")))
                         .execute("get_employee_details", {"employee_id": "EMP102"}))
    assert result.success is True
    assert result.data == payload


def test_executor_plain_text_fallback():
    session = FakeSession(
        [_tool("get_employee_details")],
        results={"get_employee_details": CallToolResult(
            content=[TextContent(type="text", text="hello")], isError=False)},
    )
    result = asyncio.run(ToolExecutor(session, _registry(_tool("get_employee_details")))
                         .execute("get_employee_details", {"employee_id": "EMP102"}))
    assert result.success is True
    assert result.data == {"text": "hello"}


def test_executor_server_error_envelope():
    payload = {"success": False, "error": "denied", "error_type": "PermissionDeniedError"}
    session = FakeSession(
        [_tool("get_employee_details")],
        results={"get_employee_details": CallToolResult(
            content=[TextContent(type="text", text=json.dumps(payload))],
            structuredContent=payload, isError=False)},
    )
    result = asyncio.run(ToolExecutor(session, _registry(_tool("get_employee_details")))
                         .execute("get_employee_details", {"employee_id": "EMP103"}))
    assert result.success is False
    assert result.error == "denied"
    assert result.error_type == "PermissionDeniedError"
    assert result.is_transport_error is False


def test_executor_protocol_error_flag():
    session = FakeSession(
        [_tool("get_employee_details")],
        results={"get_employee_details": CallToolResult(
            content=[TextContent(type="text", text="boom")], isError=True)},
    )
    result = asyncio.run(ToolExecutor(session, _registry(_tool("get_employee_details")))
                         .execute("get_employee_details", {"employee_id": "EMP102"}))
    assert result.success is False
    assert result.is_transport_error is True
    assert result.error == "boom"


def test_executor_unknown_tool_rejected_without_server_call():
    session = FakeSession([_tool("known_tool")])
    result = asyncio.run(ToolExecutor(session, _registry(_tool("known_tool")))
                         .execute("missing_tool", {}))
    assert result.success is False
    assert result.error_type == "ToolValidationError"
    assert session.calls == []


def test_executor_missing_required_arg_rejected_without_server_call():
    session = FakeSession([_tool("get_leave_balance", required=("employee_id", "leave_type"))])
    result = asyncio.run(ToolExecutor(
        session, _registry(_tool("get_leave_balance", required=("employee_id", "leave_type"))))
        .execute("get_leave_balance", {"employee_id": "EMP101"}))
    assert result.success is False
    assert "leave_type" in result.error
    assert session.calls == []


def test_executor_session_exception_is_graceful():
    session = FakeSession([_tool("get_leave_balance")], error=RuntimeError("server down"))
    result = asyncio.run(ToolExecutor(session, _registry(_tool("get_leave_balance")))
                         .execute("get_leave_balance", {"employee_id": "EMP101"}))
    assert result.success is False
    assert result.is_transport_error is True
    assert result.error_type == "RuntimeError"
    assert "server down" in result.error


def test_executor_timeout_is_graceful():
    session = FakeSession([_tool("get_leave_balance")], delay=0.5)
    executor = ToolExecutor(session, _registry(_tool("get_leave_balance")), timeout_seconds=0.05)
    result = asyncio.run(executor.execute("get_leave_balance", {"employee_id": "EMP101"}))
    assert result.success is False
    assert result.error_type == "TimeoutError"


# -- client lifecycle --------------------------------------------------------

def test_client_with_injected_session_discovers_and_calls():
    async def go():
        session = FakeSession([_tool("get_leave_balance")])
        async with HRMCPClient(session=session) as client:
            assert client.connected
            registry = await client.discover_tools()
            assert registry.names == ["get_leave_balance"]
            result = await client.call_tool("get_leave_balance", {"employee_id": "EMP101"})
            assert result.success is True
        # Injected sessions are caller-owned: close must not break them.
        assert session.calls == [("get_leave_balance", {"employee_id": "EMP101"})]

    asyncio.run(go())


def test_client_call_before_connect_raises_connection_error():
    client = HRMCPClient()
    with pytest.raises(MCPConnectionError):
        asyncio.run(client.discover_tools())


def test_sync_client_real_stdio_enter_exit_clean(tmp_path):
    # Regression: closing the sync client over real stdio raised
    # "Attempted to exit cancel scope in a different task" because the
    # anyio transport was entered/exited in different asyncio tasks.
    db_path = tmp_path / "hr.db"
    conn = init_db(db_path)
    seed(conn)
    conn.close()
    settings = Settings(
        database_path=db_path, policies_dir=ROOT_DIR / "policies",
        hr_actor_id="EMP102", hr_actor_role="employee",
    )
    with SyncMCPClient(config=MCPClientConfig.from_settings(settings)) as client:
        names = client.tool_names
        assert len(names) == 10
        result = client.call_tool(
            "get_leave_balance", {"employee_id": "EMP102", "leave_type": "Casual Leave"})
        assert result.success is True
    # __exit__ completed without raising (inside the with-block exit)


def test_sync_client_facade():
    session = FakeSession([_tool("get_leave_balance")])
    with SyncMCPClient(session=session) as client:
        assert client.tool_names == ["get_leave_balance"]
        result = client.call_tool("get_leave_balance", {"employee_id": "EMP101"})
        assert result.success is True
        assert result.data["echo"] == {"employee_id": "EMP101"}


# -- real stdio integration ---------------------------------------------------

def test_stdio_integration_discovers_and_executes_real_server(tmp_path):
    db_path = tmp_path / "hr.db"
    conn = init_db(db_path)
    seed(conn)
    conn.close()
    settings = Settings(
        database_path=db_path, policies_dir=ROOT_DIR / "policies",
        hr_actor_id="EMP102", hr_actor_role="employee",
    )
    config = MCPClientConfig.from_settings(settings)

    async def go():
        async with HRMCPClient(config=config) as client:
            names = await client.list_tool_names()
            assert len(names) == 10
            assert "get_leave_balance" in names and "submit_leave_request" in names

            balance = await client.call_tool(
                "get_leave_balance", {"employee_id": "EMP102", "leave_type": "Casual Leave"})
            assert balance.success is True
            assert balance.data["available_leave"] == 10

            denied = await client.call_tool(
                "get_employee_details", {"employee_id": "EMP103"})
            assert denied.success is False
            assert denied.error_type == "PermissionDeniedError"

            policies = await client.call_tool(
                "search_hr_policies", {"query": "maternity leave"})
            assert policies.success is True
            assert policies.data["count"] >= 1

    asyncio.run(go())


def test_unavailable_server_is_graceful_connection_error():
    config = MCPClientConfig(command="definitely-not-a-real-executable-hr-mcp-xyz")
    client = HRMCPClient(config=config)
    with pytest.raises(MCPConnectionError):
        asyncio.run(client.connect())
