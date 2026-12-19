"""Employee information service (Phase 2).

Every method takes an Actor (authenticated identity) and enforces RBAC:
- employee: own record only
- manager: own record + direct reports
- hr_admin: any record

Identity is never taken from an LLM-supplied employee_id argument alone;
the Actor comes from the authenticated session (enforced by the MCP/UI
layer in later phases).
"""

from __future__ import annotations

import sqlite3

from database.models import Actor, Employee
from services.errors import NotFoundError, PermissionDeniedError

_EMPLOYEE_QUERY = """
SELECT e.*, d.department_name
FROM employees e
JOIN departments d ON d.department_id = e.department_id
"""


def fetch_employee(conn: sqlite3.Connection, employee_id: str) -> sqlite3.Row:
    row = conn.execute(
        _EMPLOYEE_QUERY + "WHERE e.employee_id = ?", (employee_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Employee not found: {employee_id}")
    return row


def can_view_employee(actor: Actor, target_row: sqlite3.Row) -> bool:
    if actor.is_hr_admin or actor.employee_id == target_row["employee_id"]:
        return True
    return actor.role == "manager" and target_row["manager_id"] == actor.employee_id


def require_can_view(actor: Actor, target_row: sqlite3.Row) -> None:
    if not can_view_employee(actor, target_row):
        raise PermissionDeniedError(
            f"{actor.employee_id} is not authorized to access {target_row['employee_id']}'s information."
        )


class EmployeeService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def get_employee_details(self, actor: Actor, employee_id: str) -> dict:
        row = fetch_employee(self.conn, employee_id)
        require_can_view(actor, row)
        return Employee.from_row(row).to_dict(row["department_name"])

    def search_employees(self, actor: Actor, query: str = "") -> list[dict]:
        """Search by id/name/email, restricted to records the actor may view."""
        like = f"%{query.strip()}%"
        rows = self.conn.execute(
            _EMPLOYEE_QUERY
            + "WHERE (e.employee_id LIKE ? OR e.name LIKE ? OR e.email LIKE ?)"
              "  AND e.is_active = 1 ORDER BY e.employee_id",
            (like, like, like),
        ).fetchall()
        return [
            Employee.from_row(r).to_dict(r["department_name"])
            for r in rows
            if can_view_employee(actor, r)
        ]

    def get_manager_details(self, actor: Actor, employee_id: str) -> dict:
        row = fetch_employee(self.conn, employee_id)
        require_can_view(actor, row)
        if not row["manager_id"]:
            raise NotFoundError(f"{employee_id} has no manager on record.")
        manager = fetch_employee(self.conn, row["manager_id"])
        return Employee.from_row(manager).to_dict(manager["department_name"])
