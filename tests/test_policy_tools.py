"""Policy MCP tools (Phase 3), tested through the MCP server in-process."""

from tests.conftest import BOB, build_mcp, call_tool, list_tools


def test_tools_registered_with_schemas(conn):
    tools = {t.name: t for t in list_tools(build_mcp(conn, BOB))}
    assert {"search_hr_policies", "get_policy_details"} <= set(tools)
    assert "query" in tools["search_hr_policies"].inputSchema["required"]
    assert tools["search_hr_policies"].annotations.readOnlyHint is True


def test_search_hr_policies_finds_match(conn):
    result = call_tool(build_mcp(conn, BOB), "search_hr_policies", {"query": "maternity leave"})
    assert result["success"] is True
    assert result["count"] >= 1
    assert any(p["policy_id"] == "leave-policy" for p in result["results"])


def test_search_hr_policies_no_match_returns_empty_not_fabricated(conn):
    result = call_tool(build_mcp(conn, BOB), "search_hr_policies", {"query": "zzzqqqunrelated"})
    assert result == {"success": True, "count": 0, "results": []}


def test_search_hr_policies_empty_query_validation(conn):
    result = call_tool(build_mcp(conn, BOB), "search_hr_policies", {"query": "  "})
    assert result["success"] is False
    assert result["error_type"] == "ValidationError"


def test_get_policy_details_includes_content(conn):
    result = call_tool(build_mcp(conn, BOB), "get_policy_details", {"policy_id": "leave-policy"})
    assert result["success"] is True
    assert result["title"] == "Leave Policy"
    assert result["content"]  # real document text from policies/


def test_get_policy_details_unknown(conn):
    result = call_tool(build_mcp(conn, BOB), "get_policy_details", {"policy_id": "nope"})
    assert result["success"] is False
    assert result["error_type"] == "NotFoundError"
