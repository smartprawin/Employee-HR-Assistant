"""Fictional seed data for development/testing (Phase 2).

Run as a module to (re)create the local database from DATABASE_PATH:

    python -m database.seed_data            # seed if empty
    python -m database.seed_data --force    # wipe and re-seed
"""

from __future__ import annotations

import argparse
import sqlite3

from config.settings import get_settings
from database.connection import init_db

DEPARTMENTS = [
    (1, "Engineering"),
    (2, "Human Resources"),
    (3, "Finance"),
]

# employee_id, name, email, department_id, manager_id, job_title, role
EMPLOYEES = [
    ("EMP101", "Alice Sharma", "alice.sharma@example.com", 1, None, "Engineering Manager", "manager"),
    ("EMP102", "Bob Verma", "bob.verma@example.com", 1, "EMP101", "Software Engineer", "employee"),
    ("EMP103", "Carol Iyer", "carol.iyer@example.com", 1, "EMP101", "Senior Software Engineer", "employee"),
    ("EMP104", "David Khan", "david.khan@example.com", 2, None, "HR Administrator", "hr_admin"),
    ("EMP105", "Eve Nair", "eve.nair@example.com", 3, "EMP104", "Finance Analyst", "employee"),
]

# EMP101 Casual Leave matches the documented example: 12 total, 4 used, 8 available.
LEAVE_BALANCES = [
    ("EMP101", "Casual Leave", 12, 4),
    ("EMP101", "Sick Leave", 10, 2),
    ("EMP101", "Earned Leave", 15, 0),
    ("EMP102", "Casual Leave", 12, 2),
    ("EMP102", "Sick Leave", 10, 5),
    ("EMP102", "Earned Leave", 15, 3),
    ("EMP103", "Casual Leave", 12, 6),
    ("EMP103", "Sick Leave", 10, 1),
    ("EMP103", "Earned Leave", 15, 5),
    ("EMP104", "Casual Leave", 12, 1),
    ("EMP104", "Sick Leave", 10, 0),
    ("EMP104", "Earned Leave", 15, 2),
    ("EMP105", "Casual Leave", 12, 3),
    ("EMP105", "Sick Leave", 10, 4),
    ("EMP105", "Earned Leave", 15, 1),
]

# employee_id, leave_type, start_date, end_date, days, status
LEAVE_REQUESTS = [
    ("EMP102", "Casual Leave", "2026-11-02", "2026-11-04", 3, "APPROVED"),
    ("EMP102", "Sick Leave", "2026-12-07", "2026-12-08", 2, "APPROVED"),
    ("EMP103", "Earned Leave", "2026-12-21", "2026-12-25", 5, "PENDING"),
]

POLICIES = [
    ("leave-policy", "Leave Policy", "Leave", "leave_policy.md"),
    ("work-from-home-policy", "Work From Home Policy", "Work Arrangement", "work_from_home_policy.md"),
    ("employee-handbook", "Employee Handbook", "General", "employee_handbook.md"),
]


def seed(conn: sqlite3.Connection, *, force: bool = False) -> None:
    """Insert fictional data. Idempotent unless force=True (then data is wiped)."""
    if force:
        for table in ("audit_logs", "approvals", "leave_requests", "leave_balances", "hr_policies", "employees", "departments"):
            conn.execute(f"DELETE FROM {table}")
    elif conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]:
        return  # already seeded

    conn.executemany("INSERT INTO departments VALUES (?, ?)", DEPARTMENTS)
    conn.executemany(
        "INSERT INTO employees (employee_id, name, email, department_id, manager_id, job_title, role)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        EMPLOYEES,
    )
    conn.executemany("INSERT INTO leave_balances VALUES (?, ?, ?, ?)", LEAVE_BALANCES)
    conn.executemany(
        "INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, status)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        LEAVE_REQUESTS,
    )
    conn.executemany("INSERT INTO hr_policies VALUES (?, ?, ?, ?)", POLICIES)
    conn.execute(
        "INSERT INTO audit_logs (employee_id, action, status) VALUES (?, ?, ?)",
        ("SYSTEM", "seed", "success"),
    )
    conn.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the HR SQLite database.")
    parser.add_argument("--force", action="store_true", help="Wipe existing data and re-seed.")
    args = parser.parse_args()

    settings = get_settings()
    conn = init_db(settings.database_path)
    try:
        seed(conn, force=args.force)
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("employees", "departments", "leave_balances", "leave_requests", "hr_policies")
        }
    finally:
        conn.close()
    print(f"Database: {settings.database_path}")
    for table, count in counts.items():
        print(f"  {table}: {count} rows")


if __name__ == "__main__":
    main()
