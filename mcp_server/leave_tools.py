"""Leave MCP tools (Phase 3): thin wrappers over LeaveService.

Write tools (submit/cancel) act on behalf of the server-configured actor —
the requester is never taken from a tool argument. Full human-in-the-loop
approval gating is layered on top in Phase 6; for now these tools execute
the service operation directly and are flagged non-read-only/destructive
in their annotations so clients can warn users.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from config.settings import LEAVE_TYPES
from mcp_server.common import (
    ActorProvider,
    ok,
    ok_list,
    require_nonempty,
    require_positive_id,
    resolve_actor,
    run,
)
from services.errors import ValidationError
from services.leave_service import LeaveService

READ_ONLY = ToolAnnotations(title="Leave read", readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(
    title="Leave write",
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=False,
)
DESTRUCTIVE = ToolAnnotations(
    title="Cancel leave request",
    readOnlyHint=False,
    destructiveHint=True,
    idempotentHint=False,
    openWorldHint=False,
)

_LEAVE_TYPE_DESC = (
    f"Leave type; one of {', '.join(repr(t) for t in LEAVE_TYPES)}."
)


def register_leave_tools(mcp: FastMCP, service: LeaveService, actor: ActorProvider) -> None:
    @mcp.tool(annotations=READ_ONLY)
    def get_leave_balance(
        employee_id: Annotated[str, Field(description="Employee ID, e.g. 'EMP101'.")],
        leave_type: Annotated[str | None, Field(description=f"{_LEAVE_TYPE_DESC} Omit for all types.")] = None,
    ) -> dict[str, Any]:
        """Check an employee's leave balance.

        With leave_type, returns that balance (total/used/available); without
        it, returns all balances for the employee. RBAC applies.
        """
        def _call():
            eid = require_nonempty(employee_id, "employee_id")
            result = service.get_leave_balance(resolve_actor(actor), eid, leave_type or None)
            if isinstance(result, list):
                return ok_list(result, key="balances")
            return ok(result)

        return run(_call)

    @mcp.tool(annotations=READ_ONLY)
    def get_leave_history(
        employee_id: Annotated[str, Field(description="Employee ID, e.g. 'EMP102'.")],
    ) -> dict[str, Any]:
        """List an employee's leave requests, newest first. RBAC applies."""
        def _call():
            eid = require_nonempty(employee_id, "employee_id")
            return ok_list(service.get_leave_history(resolve_actor(actor), eid))

        return run(_call)

    @mcp.tool(annotations=READ_ONLY)
    def get_leave_request_status(
        request_id: Annotated[int, Field(description="Leave request ID to check.")],
    ) -> dict[str, Any]:
        """Get the current status of a single leave request. RBAC applies."""
        def _call():
            rid = require_positive_id(request_id, "request_id")
            return ok(service.get_leave_request_status(resolve_actor(actor), rid))

        return run(_call)

    @mcp.tool(annotations=WRITE)
    def submit_leave_request(
        leave_type: Annotated[str, Field(description=_LEAVE_TYPE_DESC)],
        start_date: Annotated[str, Field(description="Start date, YYYY-MM-DD (inclusive).")],
        end_date: Annotated[str, Field(description="End date, YYYY-MM-DD (inclusive).")],
    ) -> dict[str, Any]:
        """Submit a leave request for the authenticated employee.

        WRITE operation: creates a PENDING request (balance is consumed only
        when a manager/HR admin approves it). The requester is the server's
        authenticated actor, never a tool argument. Rejected if the range
        exceeds available balance or overlaps an active request.
        """
        def _call():
            if leave_type not in LEAVE_TYPES:
                raise ValidationError(
                    f"Invalid leave_type: {leave_type!r}. Expected one of {LEAVE_TYPES}."
                )
            return ok(
                service.submit_leave_request(
                    resolve_actor(actor),
                    leave_type,
                    require_nonempty(start_date, "start_date"),
                    require_nonempty(end_date, "end_date"),
                )
            )

        return run(_call)

    @mcp.tool(annotations=DESTRUCTIVE)
    def cancel_leave_request(
        request_id: Annotated[int, Field(description="PENDING leave request ID to cancel.")],
    ) -> dict[str, Any]:
        """Cancel a PENDING leave request.

        WRITE operation (destructive): only the requester or an HR admin may
        cancel, and only while the request is still PENDING.
        """
        def _call():
            rid = require_positive_id(request_id, "request_id")
            return ok(service.cancel_leave_request(resolve_actor(actor), rid))

        return run(_call)
