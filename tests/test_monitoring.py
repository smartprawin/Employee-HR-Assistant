"""Monitoring tests (Phase 8): execution logger, trace manager, redaction."""

import json

from monitoring.execution_logger import ExecutionLogger
from monitoring.redaction import redact_mapping
from monitoring.trace_manager import TraceManager


def _record(**kw):
    base = {"actor": "EMP102", "action": "chat", "query": "balance?",
            "tool": "get_leave_balance", "success": True, "status": "completed",
            "duration_ms": 42, "detail": {"selection_source": "native"}}
    base.update(kw)
    return base


def test_execution_logger_roundtrip(tmp_path):
    path = tmp_path / "logs" / "executions.jsonl"
    logger = ExecutionLogger(path)
    assert logger.log(_record()) is True
    assert logger.log(_record(success=False, status="failed")) is True
    records = logger.read_all()
    assert len(records) == 2
    assert records[0]["tool"] == "get_leave_balance"
    assert records[0]["timestamp"]
    assert records[1]["success"] is False
    assert logger.recent(1) == records[1:]
    assert len(logger) == 2


def test_execution_logger_redacts_secrets_on_disk(tmp_path):
    path = tmp_path / "exec.jsonl"
    logger = ExecutionLogger(path)
    logger.log(_record(detail={"approval_token": "tok-12345",
                                "email": "alice@example.com", "used": 2}))
    text = path.read_text(encoding="utf-8")
    assert "tok-12345" not in text
    assert "alice@example.com" not in text
    parsed = json.loads(text.strip())
    assert parsed["detail"]["approval_token"] == "***redacted***"
    assert parsed["detail"]["email"].startswith("a***@")
    assert parsed["detail"]["used"] == 2


def test_execution_logger_missing_file_and_torn_line(tmp_path):
    logger = ExecutionLogger(tmp_path / "nope.jsonl")
    assert logger.read_all() == []
    path = tmp_path / "exec.jsonl"
    path.write_text(json.dumps(_record()) + "\n{not json torn line\n", encoding="utf-8")
    assert len(ExecutionLogger(path).read_all()) == 1  # torn line skipped


def test_execution_logger_failure_is_soft(tmp_path):
    # Parent path is a file, not a directory -> OSError inside log() -> False.
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    logger = ExecutionLogger(blocker / "logs.jsonl")
    assert logger.log(_record()) is False  # never raises


def test_trace_manager_record_filter_stats():
    tm = TraceManager(max_records=3)
    tm.record("EMP102", "chat", query="a", tool="get_leave_balance", duration_ms=10)
    tm.record("EMP102", "chat", query="b", tool="get_leave_balance", success=False, duration_ms=20)
    tm.record("EMP103", "dashboard", tool="get_leave_history", duration_ms=30)
    tm.record("EMP103", "chat", tool="get_leave_balance", duration_ms=40)  # evicts first (maxlen=3)
    assert len(tm) == 3
    assert len(tm.filter(tool="get_leave_balance")) == 2
    assert len(tm.filter(success=False)) == 1
    assert len(tm.filter(actor="EMP103")) == 2
    stats = tm.stats()
    assert stats["total"] == 3 and stats["succeeded"] == 2 and stats["failed"] == 1
    assert stats["by_tool"]["get_leave_balance"] == 2
    tm.clear()
    assert len(tm) == 0 and tm.stats()["avg_duration_ms"] == 0


def test_trace_manager_timed_context():
    tm = TraceManager()
    with tm.timed("EMP102", "approve", tool="submit_leave_request") as holder:
        holder["success"] = True
    rec = tm.recent(1)[0]
    assert rec["action"] == "approve"
    assert rec["tool"] == "submit_leave_request"
    assert rec["duration_ms"] >= 0


def test_redact_mapping_shared_implementation():
    assert redact_mapping({"token": "x"}) == {"token": "***redacted***"}
    assert redact_mapping([{"password": "p"}]) == [{"password": "***redacted***"}]
    assert redact_mapping("plain") == "plain"
    assert redact_mapping(None) is None
