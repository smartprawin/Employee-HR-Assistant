-- AI-Powered Employee HR Assistant — Phase 2 schema (SQLite)
-- Tables per TECHNICAL_DOCUMENTATION.md Section 11.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS departments (
    department_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    department_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS employees (
    employee_id   TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    department_id INTEGER NOT NULL REFERENCES departments(department_id),
    manager_id    TEXT REFERENCES employees(employee_id),
    job_title     TEXT,
    role          TEXT NOT NULL DEFAULT 'employee'
                  CHECK (role IN ('employee', 'manager', 'hr_admin')),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS leave_balances (
    employee_id TEXT NOT NULL REFERENCES employees(employee_id),
    leave_type  TEXT NOT NULL,
    total_days  INTEGER NOT NULL CHECK (total_days >= 0),
    used_days   INTEGER NOT NULL DEFAULT 0 CHECK (used_days >= 0),
    PRIMARY KEY (employee_id, leave_type),
    CHECK (used_days <= total_days)
);

CREATE TABLE IF NOT EXISTS leave_requests (
    request_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id  TEXT NOT NULL REFERENCES employees(employee_id),
    leave_type   TEXT NOT NULL,
    start_date   TEXT NOT NULL,  -- ISO YYYY-MM-DD
    end_date     TEXT NOT NULL,  -- ISO YYYY-MM-DD, >= start_date
    days         INTEGER NOT NULL CHECK (days > 0),
    status       TEXT NOT NULL DEFAULT 'PENDING'
                 CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')),
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    decided_by   TEXT REFERENCES employees(employee_id),
    decided_at   TEXT,
    CHECK (end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS hr_policies (
    policy_id     TEXT PRIMARY KEY,  -- slug, e.g. 'leave-policy'
    title         TEXT NOT NULL,
    category      TEXT NOT NULL,
    document_path TEXT NOT NULL      -- relative to POLICIES_DIR
);

CREATE TABLE IF NOT EXISTS approvals (
    approval_id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES leave_requests(request_id),
    approver_id TEXT NOT NULL REFERENCES employees(employee_id),
    status      TEXT NOT NULL CHECK (status IN ('APPROVED', 'REJECTED')),
    approved_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL,
    action      TEXT NOT NULL,
    timestamp   TEXT NOT NULL DEFAULT (datetime('now')),
    status      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_employees_manager ON employees(manager_id);
CREATE INDEX IF NOT EXISTS idx_leave_requests_employee ON leave_requests(employee_id, status);
CREATE INDEX IF NOT EXISTS idx_audit_logs_employee ON audit_logs(employee_id, timestamp);
