"""Leave management service (Phase 2).

Rules enforced here (Phase 3 MCP tools will call this layer):
- Reads follow the same RBAC as EmployeeService (self / manager / HR admin).
- submit creates a PENDING request only — balance is consumed on approve.
  (The Phase 6 approval gate sits above this in the MCP/UI layer.)
- Dates are ISO YYYY-MM-DD; duration is inclusive calendar days
  (e.g. Jan 5 → Jan 7 = 3 days), matching the documented example.
- Overlapping PENDING/APPROVED requests for the same employee are rejected.
- Only the requester (or HR admin) may cancel, and only while PENDING.
- Only the employee's manager or an HR admin (never the requester) may
  approve/reject; approving re-checks balance and consumes it atomically.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from config.settings import LEAVE_TYPES
from database.models import Actor, LeaveBalance, LeaveRequest
from services.employee_service import fetch_employee, require_can_view
from services.errors import NotFoundError, PermissionDeniedError, ValidationError

ACTIVE_STATUSES = ("PENDING", "APPROVED")


def _parse_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Invalid {field}: {value!r}. Expected YYYY-MM-DD.") from exc


class LeaveService:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # -- internal helpers -------------------------------------------------

    def _audit(self, employee_id: str, action: str, status: str) -> None:
        self.conn.execute(
            "INSERT INTO audit_logs (employee_id, action, status) VALUES (?, ?, ?)",
            (employee_id, action, status),
        )

    def _balance_row(self, employee_id: str, leave_type: str) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM leave_balances WHERE employee_id = ? AND leave_type = ?",
            (employee_id, leave_type),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"No {leave_type} balance on record for {employee_id}."
            )
        return row

    def _request_row(self, request_id: int) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM leave_requests WHERE request_id = ?", (request_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Leave request not found: {request_id}")
        return row

    def _require_can_view_request(self, actor: Actor, row: sqlite3.Row) -> None:
        require_can_view(actor, fetch_employee(self.conn, row["employee_id"]))

    # -- reads ------------------------------------------------------------

    def get_leave_balance(
        self, actor: Actor, employee_id: str, leave_type: str | None = None
    ) -> dict | list[dict]:
        """Single-type call returns the documented contract dict; no
        leave_type returns all balances for the employee."""
        require_can_view(actor, fetch_employee(self.conn, employee_id))
        if leave_type:
            return LeaveBalance.from_row(self._balance_row(employee_id, leave_type)).to_dict()
        rows = self.conn.execute(
            "SELECT * FROM leave_balances WHERE employee_id = ? ORDER BY leave_type",
            (employee_id,),
        ).fetchall()
        return [LeaveBalance.from_row(r).to_dict() for r in rows]

    def get_leave_history(self, actor: Actor, employee_id: str) -> list[dict]:
        require_can_view(actor, fetch_employee(self.conn, employee_id))
        rows = self.conn.execute(
            "SELECT * FROM leave_requests WHERE employee_id = ? ORDER BY request_id DESC",
            (employee_id,),
        ).fetchall()
        return [LeaveRequest.from_row(r).to_dict() for r in rows]

    def get_leave_request_status(self, actor: Actor, request_id: int) -> dict:
        row = self._request_row(request_id)
        self._require_can_view_request(actor, row)
        return LeaveRequest.from_row(row).to_dict()

    # -- writes -----------------------------------------------------------

    def submit_leave_request(
        self, actor: Actor, leave_type: str, start_date: str, end_date: str
    ) -> dict:
        """Submit for the authenticated actor only. Creates a PENDING request."""
        if leave_type not in LEAVE_TYPES:
            raise ValidationError(
                f"Invalid leave_type: {leave_type!r}. Expected one of {LEAVE_TYPES}."
            )
        start, end = _parse_date(start_date, "start_date"), _parse_date(end_date, "end_date")
        if end < start:
            raise ValidationError("end_date must be on or after start_date.")
        days = (end - start).days + 1

        balance = LeaveBalance.from_row(self._balance_row(actor.employee_id, leave_type))
        if days > balance.available_days:
            raise ValidationError(
                f"Insufficient {leave_type} balance: requested {days} day(s), "
                f"available {balance.available_days}."
            )

        overlap = self.conn.execute(
            "SELECT COUNT(*) FROM leave_requests WHERE employee_id = ?"
            " AND status IN (?, ?) AND start_date <= ? AND end_date >= ?",
            (actor.employee_id, *ACTIVE_STATUSES, end.isoformat(), start.isoformat()),
        ).fetchone()[0]
        if overlap:
            raise ValidationError("Dates overlap an existing pending/approved leave request.")

        with self.conn:  # transaction: request + audit together
            cur = self.conn.execute(
                "INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days)"
                " VALUES (?, ?, ?, ?, ?)",
                (actor.employee_id, leave_type, start.isoformat(), end.isoformat(), days),
            )
            request_id = cur.lastrowid
            self._audit(actor.employee_id, f"submit_leave_request:{request_id}", "PENDING")
        return self.get_leave_request_status(actor, request_id)

    def cancel_leave_request(self, actor: Actor, request_id: int) -> dict:
        row = self._request_row(request_id)
        if not (actor.is_hr_admin or actor.employee_id == row["employee_id"]):
            raise PermissionDeniedError("Only the requester or an HR administrator may cancel this request.")
        if row["status"] != "PENDING":
            raise ValidationError(f"Only PENDING requests can be cancelled (current: {row['status']}).")
        with self.conn:
            self.conn.execute(
                "UPDATE leave_requests SET status = 'CANCELLED' WHERE request_id = ?",
                (request_id,),
            )
            self._audit(row["employee_id"], f"cancel_leave_request:{request_id}", "CANCELLED")
        return self.get_leave_request_status(actor, request_id)

    def decide_leave_request(self, actor: Actor, request_id: int, approve: bool) -> dict:
        """Manager/HR decision. Approving consumes balance and logs an approval."""
        row = self._request_row(request_id)
        if not actor.can_approve:
            raise PermissionDeniedError("Only managers or HR administrators may decide leave requests.")
        if actor.employee_id == row["employee_id"]:
            raise PermissionDeniedError("You cannot approve/reject your own leave request.")
        target = fetch_employee(self.conn, row["employee_id"])
        if not (actor.is_hr_admin or target["manager_id"] == actor.employee_id):
            raise PermissionDeniedError("Only the employee's manager or an HR administrator may decide this request.")
        if row["status"] != "PENDING":
            raise ValidationError(f"Request already decided (current: {row['status']}).")

        new_status = "APPROVED" if approve else "REJECTED"
        with self.conn:
            if approve:
                balance = LeaveBalance.from_row(
                    self._balance_row(row["employee_id"], row["leave_type"])
                )
                if row["days"] > balance.available_days:
                    raise ValidationError(
                        f"Insufficient {row['leave_type']} balance at approval: "
                        f"requested {row['days']} day(s), available {balance.available_days}."
                    )
                self.conn.execute(
                    "UPDATE leave_balances SET used_days = used_days + ?"
                    " WHERE employee_id = ? AND leave_type = ?",
                    (row["days"], row["employee_id"], row["leave_type"]),
                )
                self.conn.execute(
                    "INSERT INTO approvals (request_id, approver_id, status) VALUES (?, ?, 'APPROVED')",
                    (request_id, actor.employee_id),
                )
            self.conn.execute(
                "UPDATE leave_requests SET status = ?, decided_by = ?, decided_at = datetime('now')"
                " WHERE request_id = ?",
                (new_status, actor.employee_id, request_id),
            )
            self._audit(row["employee_id"], f"decide_leave_request:{request_id}", new_status)
        return self.get_leave_request_status(actor, request_id)
