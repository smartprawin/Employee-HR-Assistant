"""Dataclass models mirroring the SQLite schema (Phase 2).

Authorization is expressed with Actor: the authenticated identity derived
from the session — never an employee_id supplied by the LLM. Services take
an Actor and enforce who may read/write what.
"""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3

ROLES = ("employee", "manager", "hr_admin")
LEAVE_STATUSES = ("PENDING", "APPROVED", "REJECTED", "CANCELLED")


@dataclass(frozen=True)
class Actor:
    """Authenticated caller. Built from the session, not from LLM input."""

    employee_id: str
    role: str = "employee"

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise ValueError(f"Invalid role: {self.role!r} (expected one of {ROLES})")

    @property
    def is_hr_admin(self) -> bool:
        return self.role == "hr_admin"

    @property
    def can_approve(self) -> bool:
        return self.role in ("manager", "hr_admin")


@dataclass(frozen=True)
class Department:
    department_id: int
    department_name: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Department":
        return cls(row["department_id"], row["department_name"])

    def to_dict(self) -> dict:
        return {"department_id": self.department_id, "department_name": self.department_name}


@dataclass(frozen=True)
class Employee:
    employee_id: str
    name: str
    email: str
    department_id: int
    manager_id: str | None
    job_title: str | None
    role: str
    is_active: bool = True

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Employee":
        return cls(
            employee_id=row["employee_id"],
            name=row["name"],
            email=row["email"],
            department_id=row["department_id"],
            manager_id=row["manager_id"],
            job_title=row["job_title"],
            role=row["role"],
            is_active=bool(row["is_active"]),
        )

    def to_dict(self, department_name: str | None = None) -> dict:
        data = {
            "employee_id": self.employee_id,
            "name": self.name,
            "email": self.email,
            "department_id": self.department_id,
            "department_name": department_name,
            "manager_id": self.manager_id,
            "job_title": self.job_title,
            "role": self.role,
            "is_active": self.is_active,
        }
        return data


@dataclass(frozen=True)
class LeaveBalance:
    employee_id: str
    leave_type: str
    total_days: int
    used_days: int

    @property
    def available_days(self) -> int:
        return self.total_days - self.used_days

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "LeaveBalance":
        return cls(row["employee_id"], row["leave_type"], row["total_days"], row["used_days"])

    def to_dict(self, *, include_available: bool = True) -> dict:
        data = {
            "success": True,
            "employee_id": self.employee_id,
            "leave_type": self.leave_type,
            "total_leave": self.total_days,
            "used_leave": self.used_days,
        }
        if include_available:
            data["available_leave"] = self.available_days
        return data


@dataclass(frozen=True)
class LeaveRequest:
    request_id: int
    employee_id: str
    leave_type: str
    start_date: str
    end_date: str
    days: int
    status: str
    created_at: str
    decided_by: str | None = None
    decided_at: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "LeaveRequest":
        return cls(
            request_id=row["request_id"],
            employee_id=row["employee_id"],
            leave_type=row["leave_type"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            days=row["days"],
            status=row["status"],
            created_at=row["created_at"],
            decided_by=row["decided_by"],
            decided_at=row["decided_at"],
        )

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "employee_id": self.employee_id,
            "leave_type": self.leave_type,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "days": self.days,
            "status": self.status,
            "created_at": self.created_at,
            "decided_by": self.decided_by,
            "decided_at": self.decided_at,
        }


@dataclass(frozen=True)
class Policy:
    policy_id: str
    title: str
    category: str
    document_path: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Policy":
        return cls(row["policy_id"], row["title"], row["category"], row["document_path"])

    def to_dict(self, **extra) -> dict:
        data = {
            "policy_id": self.policy_id,
            "title": self.title,
            "category": self.category,
            "document_path": self.document_path,
        }
        data.update(extra)
        return data
