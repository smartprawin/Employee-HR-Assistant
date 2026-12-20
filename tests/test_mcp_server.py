"""MCP server registry tests (Phase 3): all 10 tools, schemas, actor config."""

from config.settings import ROOT_DIR, Settings
from database.connection import init_db
from database.seed_data import seed
from mcp_server.server import SERVER_NAME, create_server
from tests.conftest import BOB, build_mcp, call_tool, list_tools

EXPECTED_TOOLS = {
    "get_employee_details", "search_employees", "get_manager_details",
    "get_leave_balance", "get_leave_history", "submit_leave_request",
    "cancel_leave_request", "get_leave_request_status",
    "search_hr_policies", "get_policy_details",
}

READ_TOOLS = EXPECTED_TOOLS - {"submit_leave_request", "cancel_leave_request"}


def test_server_registers_exactly_the_10_hr_tools(conn):
    tools = list_tools(build_mcp(conn, BOB))
    assert {t.name for t in tools} == EXPECTED_TOOLS
    for tool in tools:
        assert tool.description, f"{tool.name} missing description"
        assert tool.inputSchema["type"] == "object"
        assert tool.inputSchema["properties"] is not None


def test_read_tools_are_read_only_and_writes_are_not(conn):
    by_name = {t.name: t for t in list_tools(build_mcp(conn, BOB))}
    for name in READ_TOOLS:
        assert by_name[name].annotations.readOnlyHint is True, name
    for name in ("submit_leave_request", "cancel_leave_request"):
        assert by_name[name].annotations.readOnlyHint is False, name


def test_create_server_builds_own_connection_from_settings(tmp_path):
    db_path = tmp_path / "hr.db"
    settings = Settings(database_path=db_path, policies_dir=ROOT_DIR / "policies")
    conn = init_db(db_path)
    seed(conn)
    conn.close()

    server = create_server(settings=settings)  # actor defaults to settings.actor()
    result = call_tool(server, "get_leave_balance",
                       {"employee_id": "EMP101", "leave_type": "Casual Leave"})
    assert result["success"] is True
    assert result["available_leave"] == 8


def test_settings_actor_env_override(monkeypatch):
    monkeypatch.setenv("HR_ACTOR_ID", "EMP102")
    monkeypatch.setenv("HR_ACTOR_ROLE", "employee")
    actor = Settings.from_env().actor()
    assert (actor.employee_id, actor.role) == ("EMP102", "employee")


def test_server_name():
    assert SERVER_NAME == "employee-hr-assistant"
