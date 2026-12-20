"""Employee MCP tools (Phase 3): thin wrappers over EmployeeService."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from mcp_server.common import ActorProvider, ok, ok_list, require_nonempty, resolve_actor, run
from services.employee_service import EmployeeService

READ_ONLY = ToolAnnotations(title="Employee read", readOnlyHint=True, openWorldHint=False)


def register_employee_tools(
    mcp: FastMCP, service: EmployeeService, actor: ActorProvider
) -> None:
    @mcp.tool(annotations=READ_ONLY)
    def get_employee_details(
        employee_id: Annotated[str, Field(description="Employee ID, e.g. 'EMP101'.")],
    ) -> dict[str, Any]:
        """Get an employee's profile (name, email, department, job title, manager).

        Access follows RBAC: employees see their own record, managers also
        their direct reports, HR admins any record.
        """
        def _call():
            eid = require_nonempty(employee_id, "employee_id")
            return ok(service.get_employee_details(resolve_actor(actor), eid))

        return run(_call)

    @mcp.tool(annotations=READ_ONLY)
    def search_employees(
        query: Annotated[str, Field(description="Name, ID, or email fragment; empty returns all visible employees.")] = "",
    ) -> dict[str, Any]:
        """Search employees by ID, name, or email fragment.

        Only records the authenticated actor may view (per RBAC) are returned.
        """
        def _call():
            return ok_list(service.search_employees(resolve_actor(actor), query or ""))

        return run(_call)

    @mcp.tool(annotations=READ_ONLY)
    def get_manager_details(
        employee_id: Annotated[str, Field(description="Employee ID whose manager to look up, e.g. 'EMP102'.")],
    ) -> dict[str, Any]:
        """Get the manager's profile for an employee."""
        def _call():
            eid = require_nonempty(employee_id, "employee_id")
            return ok(service.get_manager_details(resolve_actor(actor), eid))

        return run(_call)
