"""Employee MCP tools (Phase 3), tested through the MCP server in-process."""

from tests.conftest import ALICE, BOB, DAVID, build_mcp, call_tool, list_tools


def test_tools_registered_with_schemas(conn):
    tools = {t.name: t for t in list_tools(build_mcp(conn, BOB))}
    assert {"get_employee_details", "search_employees", "get_manager_details"} <= set(tools)
    schema = tools["get_employee_details"].inputSchema
    assert "employee_id" in schema["properties"]
    assert "employee_id" in schema["required"]
    assert tools["get_employee_details"].description
    assert tools["get_employee_details"].annotations.readOnlyHint is True


def test_get_employee_details_own_record(conn):
    result = call_tool(build_mcp(conn, BOB), "get_employee_details", {"employee_id": "EMP102"})
    assert result["success"] is True
    assert result["name"] == "Bob Verma"
    assert result["department_name"] == "Engineering"


def test_get_employee_details_denied_for_peer(conn):
    result = call_tool(build_mcp(conn, BOB), "get_employee_details", {"employee_id": "EMP103"})
    assert result["success"] is False
    assert result["error_type"] == "PermissionDeniedError"


def test_get_employee_details_unknown_employee(conn):
    result = call_tool(build_mcp(conn, DAVID), "get_employee_details", {"employee_id": "EMP999"})
    assert result["success"] is False
    assert result["error_type"] == "NotFoundError"


def test_get_employee_details_empty_id_validation(conn):
    result = call_tool(build_mcp(conn, BOB), "get_employee_details", {"employee_id": "  "})
    assert result["success"] is False
    assert result["error_type"] == "ValidationError"


def test_search_employees_respects_rbac(conn):
    # Bob (employee) only sees himself; HR admin sees everyone matching.
    bob_view = call_tool(build_mcp(conn, BOB), "search_employees", {"query": ""})
    assert bob_view["success"] is True
    assert [r["employee_id"] for r in bob_view["results"]] == ["EMP102"]

    hr_view = call_tool(build_mcp(conn, DAVID), "search_employees", {"query": "EMP10"})
    assert hr_view["count"] >= 2


def test_search_employees_no_match(conn):
    result = call_tool(build_mcp(conn, DAVID), "search_employees", {"query": "zzz-no-match"})
    assert result == {"success": True, "count": 0, "results": []}


def test_get_manager_details(conn):
    result = call_tool(build_mcp(conn, BOB), "get_manager_details", {"employee_id": "EMP102"})
    assert result["success"] is True
    assert result["employee_id"] == "EMP101"
    assert result["name"] == "Alice Sharma"


def test_get_manager_details_none_on_record(conn):
    result = call_tool(build_mcp(conn, ALICE), "get_manager_details", {"employee_id": "EMP101"})
    assert result["success"] is False
    assert result["error_type"] == "NotFoundError"
