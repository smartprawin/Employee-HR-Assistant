"""Leave service: balance, history, submit/cancel/decide, RBAC, validation."""

import pytest

from services.errors import NotFoundError, PermissionDeniedError, ValidationError
from tests.conftest import ALICE, BOB, CAROL, DAVID


def test_balance_matches_documented_contract(leave):
    result = leave.get_leave_balance(ALICE, "EMP101", "Casual Leave")
    assert result == {
        "success": True,
        "employee_id": "EMP101",
        "leave_type": "Casual Leave",
        "total_leave": 12,
        "used_leave": 4,
        "available_leave": 8,
    }


def test_balance_all_types(leave):
    results = leave.get_leave_balance(BOB, "EMP102")
    by_type = {r["leave_type"]: r for r in results}
    assert by_type["Casual Leave"]["available_leave"] == 10
    assert by_type["Sick Leave"]["available_leave"] == 5


def test_balance_denied_for_peer(leave):
    with pytest.raises(PermissionDeniedError):
        leave.get_leave_balance(BOB, "EMP103", "Casual Leave")


def test_balance_unknown_leave_type(leave):
    with pytest.raises(NotFoundError):
        leave.get_leave_balance(BOB, "EMP102", "Sabbatical")


def test_history_includes_seeded_requests(leave):
    history = leave.get_leave_history(BOB, "EMP102")
    assert {r["status"] for r in history} == {"APPROVED"}
    assert len(history) == 2


def test_submit_creates_pending_without_consuming_balance(leave):
    created = leave.submit_leave_request(BOB, "Casual Leave", "2027-01-05", "2027-01-07")
    assert created["status"] == "PENDING"
    assert created["days"] == 3
    assert created["employee_id"] == "EMP102"
    balance = leave.get_leave_balance(BOB, "EMP102", "Casual Leave")
    assert balance["used_leave"] == 2  # unchanged until approval


def test_submit_insufficient_balance_rejected(leave):
    # Bob has 5 Sick Leave days available; ask for 10.
    with pytest.raises(ValidationError, match="Insufficient"):
        leave.submit_leave_request(BOB, "Sick Leave", "2027-02-01", "2027-02-10")


def test_submit_end_before_start_rejected(leave):
    with pytest.raises(ValidationError):
        leave.submit_leave_request(BOB, "Casual Leave", "2027-01-07", "2027-01-05")


def test_submit_bad_date_rejected(leave):
    with pytest.raises(ValidationError):
        leave.submit_leave_request(BOB, "Casual Leave", "Jan 5 2027", "2027-01-07")


def test_submit_invalid_leave_type_rejected(leave):
    with pytest.raises(ValidationError):
        leave.submit_leave_request(BOB, "Annual", "2027-01-05", "2027-01-06")


def test_submit_overlap_rejected(leave):
    leave.submit_leave_request(BOB, "Casual Leave", "2027-03-01", "2027-03-03")
    with pytest.raises(ValidationError, match="overlap"):
        leave.submit_leave_request(BOB, "Casual Leave", "2027-03-03", "2027-03-05")


def test_cancel_own_pending_request(leave):
    created = leave.submit_leave_request(BOB, "Casual Leave", "2027-04-01", "2027-04-02")
    cancelled = leave.cancel_leave_request(BOB, created["request_id"])
    assert cancelled["status"] == "CANCELLED"


def test_cancel_approved_request_rejected(leave):
    history = leave.get_leave_history(BOB, "EMP102")
    approved = next(r for r in history if r["status"] == "APPROVED")
    with pytest.raises(ValidationError):
        leave.cancel_leave_request(BOB, approved["request_id"])


def test_cancel_others_request_denied(leave):
    created = leave.submit_leave_request(CAROL, "Casual Leave", "2027-05-03", "2027-05-04")
    with pytest.raises(PermissionDeniedError):
        leave.cancel_leave_request(BOB, created["request_id"])


def test_manager_approves_and_balance_is_consumed(leave):
    created = leave.submit_leave_request(BOB, "Casual Leave", "2027-06-07", "2027-06-09")
    decided = leave.decide_leave_request(ALICE, created["request_id"], approve=True)
    assert decided["status"] == "APPROVED"
    assert decided["decided_by"] == "EMP101"
    balance = leave.get_leave_balance(BOB, "EMP102", "Casual Leave")
    assert balance["used_leave"] == 2 + 3


def test_manager_rejects_without_balance_change(leave):
    created = leave.submit_leave_request(BOB, "Casual Leave", "2027-07-05", "2027-07-06")
    decided = leave.decide_leave_request(ALICE, created["request_id"], approve=False)
    assert decided["status"] == "REJECTED"
    assert leave.get_leave_balance(BOB, "EMP102", "Casual Leave")["used_leave"] == 2


def test_employee_cannot_decide(leave):
    created = leave.submit_leave_request(BOB, "Casual Leave", "2027-08-02", "2027-08-03")
    with pytest.raises(PermissionDeniedError):
        leave.decide_leave_request(CAROL, created["request_id"], approve=True)


def test_cannot_decide_own_request(leave):
    created = leave.submit_leave_request(ALICE, "Casual Leave", "2027-09-06", "2027-09-07")
    with pytest.raises(PermissionDeniedError):
        leave.decide_leave_request(ALICE, created["request_id"], approve=True)


def test_decide_twice_rejected(leave):
    created = leave.submit_leave_request(BOB, "Casual Leave", "2027-10-04", "2027-10-05")
    leave.decide_leave_request(ALICE, created["request_id"], approve=False)
    with pytest.raises(ValidationError):
        leave.decide_leave_request(ALICE, created["request_id"], approve=True)


def test_status_unknown_request_raises(leave):
    with pytest.raises(NotFoundError):
        leave.get_leave_request_status(DAVID, 9999)


def test_audit_log_written_on_submit(leave, conn):
    leave.submit_leave_request(BOB, "Casual Leave", "2027-11-01", "2027-11-02")
    row = conn.execute(
        "SELECT status FROM audit_logs WHERE employee_id = 'EMP102' ORDER BY log_id DESC LIMIT 1"
    ).fetchone()
    assert row["status"] == "PENDING"
