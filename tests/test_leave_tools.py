"""Leave MCP tools (Phase 3), tested through the MCP server in-process."""

from tests.conftest import ALICE, BOB, CAROL, DAVID, build_mcp, call_tool, list_tools


def test_tools_registered_with_schemas_and_write_annotations(conn):
    tools = {t.name: t for t in list_tools(build_mcp(conn, BOB))}
    assert {
        "get_leave_balance", "get_leave_history", "get_leave_request_status",
        "submit_leave_request", "cancel_leave_request",
    } <= set(tools)
    submit = tools["submit_leave_request"]
    # The requester is the server actor, never a tool argument.
    assert "employee_id" not in submit.inputSchema["properties"]
    assert submit.annotations.readOnlyHint is False
    assert tools["cancel_leave_request"].annotations.destructiveHint is True
    assert tools["get_leave_balance"].annotations.readOnlyHint is True


def test_get_leave_balance_single_type_contract(conn):
    result = call_tool(
        build_mcp(conn, ALICE), "get_leave_balance",
        {"employee_id": "EMP101", "leave_type": "Casual Leave"},
    )
    assert result == {
        "success": True, "employee_id": "EMP101", "leave_type": "Casual Leave",
        "total_leave": 12, "used_leave": 4, "available_leave": 8,
    }


def test_get_leave_balance_all_types(conn):
    result = call_tool(build_mcp(conn, BOB), "get_leave_balance", {"employee_id": "EMP102"})
    assert result["success"] is True
    assert {b["leave_type"] for b in result["balances"]} == {
        "Casual Leave", "Sick Leave", "Earned Leave",
    }


def test_get_leave_balance_denied_for_peer(conn):
    result = call_tool(
        build_mcp(conn, BOB), "get_leave_balance",
        {"employee_id": "EMP103", "leave_type": "Casual Leave"},
    )
    assert result["success"] is False
    assert result["error_type"] == "PermissionDeniedError"


def test_get_leave_history(conn):
    result = call_tool(build_mcp(conn, BOB), "get_leave_history", {"employee_id": "EMP102"})
    assert result["success"] is True
    assert result["count"] == 2
    assert {r["status"] for r in result["results"]} == {"APPROVED"}


def test_submit_then_status_then_cancel_as_requester(conn):
    server = build_mcp(conn, BOB)
    created = call_tool(server, "submit_leave_request", {
        "leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07",
    })
    assert created["success"] is True
    assert created["status"] == "PENDING"
    assert created["employee_id"] == "EMP102"  # from actor, not arguments
    assert created["days"] == 3

    status = call_tool(server, "get_leave_request_status", {"request_id": created["request_id"]})
    assert status["success"] is True
    assert status["status"] == "PENDING"

    cancelled = call_tool(server, "cancel_leave_request", {"request_id": created["request_id"]})
    assert cancelled["success"] is True
    assert cancelled["status"] == "CANCELLED"


def test_submit_invalid_leave_type(conn):
    result = call_tool(build_mcp(conn, BOB), "submit_leave_request", {
        "leave_type": "Annual", "start_date": "2027-01-05", "end_date": "2027-01-06",
    })
    assert result["success"] is False
    assert result["error_type"] == "ValidationError"


def test_submit_insufficient_balance(conn):
    result = call_tool(build_mcp(conn, BOB), "submit_leave_request", {
        "leave_type": "Sick Leave", "start_date": "2027-02-01", "end_date": "2027-02-10",
    })
    assert result["success"] is False
    assert "Insufficient" in result["error"]


def test_submit_end_before_start(conn):
    result = call_tool(build_mcp(conn, BOB), "submit_leave_request", {
        "leave_type": "Casual Leave", "start_date": "2027-01-07", "end_date": "2027-01-05",
    })
    assert result["success"] is False
    assert result["error_type"] == "ValidationError"


def test_cancel_others_request_denied(conn):
    server = build_mcp(conn, CAROL)
    created = call_tool(server, "submit_leave_request", {
        "leave_type": "Casual Leave", "start_date": "2027-05-03", "end_date": "2027-05-04",
    })
    result = call_tool(build_mcp(conn, BOB), "cancel_leave_request", {"request_id": created["request_id"]})
    assert result["success"] is False
    assert result["error_type"] == "PermissionDeniedError"


def test_status_unknown_request(conn):
    result = call_tool(build_mcp(conn, DAVID), "get_leave_request_status", {"request_id": 9999})
    assert result["success"] is False
    assert result["error_type"] == "NotFoundError"


def test_invalid_request_id_validation(conn):
    result = call_tool(build_mcp(conn, BOB), "get_leave_request_status", {"request_id": 0})
    assert result["success"] is False
    assert result["error_type"] == "ValidationError"
