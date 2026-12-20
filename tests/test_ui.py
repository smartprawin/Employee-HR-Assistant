"""Streamlit UI tests (Phase 7).

Pure-helper tests run anywhere; AppTest smoke tests render app.py in-process
against a seeded temp DB (no Ollama needed — the app connects to the MCP
server lazily, and only the dashboard-load test triggers that).
"""

from pathlib import Path

from app import (
    actor_options_from_employees,
    balances_to_rows,
    build_trace,
    history_to_rows,
    redact_mapping,
    settings_for_actor,
)
from config.settings import ROOT_DIR, Settings
from database.connection import init_db
from database.models import Actor
from database.seed_data import seed


# -- pure helpers --------------------------------------------------------------

def test_redact_mapping_masks_tokens_and_emails():
    data = {
        "approval_token": "abc123",
        "nested": {"Authorization": "Bearer x", "email": "alice@example.com", "keep": 1},
        "rows": [{"token": "t", "name": "Bob"}],
    }
    out = redact_mapping(data)
    assert out["approval_token"] == "***redacted***"
    assert out["nested"]["Authorization"] == "***redacted***"
    assert out["nested"]["email"].startswith("a***@example.com")
    assert out["nested"]["keep"] == 1
    assert out["rows"][0]["token"] == "***redacted***"
    assert out["rows"][0]["name"] == "Bob"


def test_actor_options_from_employees():
    opts = actor_options_from_employees([
        {"employee_id": "EMP101", "role": "manager"},
        {"employee_id": "EMP102", "role": "employee"},
        {"name": "no id"},
    ])
    assert [(o.employee_id, o.role) for o in opts] == [("EMP101", "manager"), ("EMP102", "employee")]


def test_settings_for_actor_switches_both_agent_and_server_actor(tmp_path):
    base = Settings(database_path=tmp_path / "x.db", policies_dir=ROOT_DIR / "policies")
    bob_settings = settings_for_actor(base, Actor("EMP102", "employee"))
    assert bob_settings.hr_actor_id == "EMP102"
    assert bob_settings.hr_actor_role == "employee"
    assert bob_settings.actor() == Actor("EMP102", "employee")
    assert base.hr_actor_id == "EMP104"  # original untouched (frozen dataclass)


def test_build_trace_redacts_detail():
    trace = build_trace("EMP102", "chat", query="balance?", tool="get_leave_balance",
                        duration_ms=123.6, detail={"token": "secret-token", "ok": True})
    assert trace["duration_ms"] == 124
    assert trace["detail"]["token"] == "***redacted***"
    assert trace["status"] == "completed"


def test_dashboard_row_shapes():
    balances = {"success": True, "balances": [
        {"leave_type": "Casual Leave", "total_leave": 12, "used_leave": 2, "available_leave": 10}]}
    assert balances_to_rows(balances) == [
        {"Leave type": "Casual Leave", "Total": 12, "Used": 2, "Available": 10}]
    history = {"results": [
        {"request_id": 1, "leave_type": "Casual Leave", "start_date": "2026-11-02",
         "end_date": "2026-11-04", "days": 3, "status": "APPROVED"}]}
    assert history_to_rows(history)[0]["Status"] == "APPROVED"
    assert balances_to_rows(None) == [] and history_to_rows(None) == []


# -- AppTest smoke ---------------------------------------------------------------

def _seeded_env(tmp_path, monkeypatch):
    db_path = tmp_path / "hr.db"
    conn = init_db(db_path)
    seed(conn)
    conn.close()
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("HR_ACTOR_ID", "EMP102")
    monkeypatch.setenv("HR_ACTOR_ROLE", "employee")
    return db_path


def _app():
    from streamlit.testing.v1 import AppTest

    return AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=60)


def test_app_loads_chat_screen_without_exception(tmp_path, monkeypatch):
    _seeded_env(tmp_path, monkeypatch)
    at = _app().run()
    assert not at.exception
    assert len(at.chat_input) == 1
    assert at.sidebar.radio[0].options[0].startswith("💬")


def test_app_approval_and_monitoring_screens_render(tmp_path, monkeypatch):
    _seeded_env(tmp_path, monkeypatch)
    at = _app().run()
    at.sidebar.radio[0].set_value("✅ Approval Center").run()
    assert not at.exception
    assert any("No pending approvals" in s.value for s in at.success)

    at.sidebar.radio[0].set_value("🔍 Monitoring").run()
    assert not at.exception
    assert any("No activity yet" in i.value for i in at.info)


def test_app_dashboard_loads_real_data(tmp_path, monkeypatch):
    _seeded_env(tmp_path, monkeypatch)
    at = _app().run()
    at.sidebar.radio[0].set_value("📊 Dashboard").run()
    assert not at.exception
    load_btn = next(b for b in at.button if "Load / refresh" in b.label)
    load_btn.click().run(timeout=120)
    assert not at.exception
    # Bob Verma profile + balance metrics rendered from the real MCP server.
    assert any("Leave balances" in h.value for h in at.subheader)
