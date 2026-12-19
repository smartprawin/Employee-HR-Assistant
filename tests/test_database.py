"""Database layer: schema creation, seed idempotency, FK enforcement."""

import sqlite3

from database.connection import init_db
from database.seed_data import seed


def test_init_db_creates_all_tables(tmp_path):
    conn = init_db(tmp_path / "hr.db")
    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"employees", "departments", "leave_balances", "leave_requests",
            "hr_policies", "approvals", "audit_logs"} <= tables
    conn.close()


def test_seed_is_idempotent(tmp_path):
    conn = init_db(tmp_path / "hr.db")
    seed(conn)
    seed(conn)  # second call must be a no-op
    count = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
    assert count == 5
    conn.close()


def test_seed_force_reseeds(tmp_path):
    conn = init_db(tmp_path / "hr.db")
    seed(conn)
    conn.execute("DELETE FROM leave_balances WHERE employee_id = 'EMP105'")
    conn.execute("DELETE FROM employees WHERE employee_id = 'EMP105'")
    conn.commit()
    seed(conn, force=True)
    count = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
    assert count == 5
    conn.close()


def test_foreign_keys_enforced(tmp_path):
    conn = init_db(tmp_path / "hr.db")
    try:
        conn.execute(
            "INSERT INTO leave_balances VALUES ('EMP999', 'Casual Leave', 12, 0)"
        )
        conn.commit()
        raise AssertionError("expected IntegrityError")
    except sqlite3.IntegrityError:
        conn.rollback()
    finally:
        conn.close()
