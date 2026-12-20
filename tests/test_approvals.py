"""Approval manager tests (Phase 6): ownership, payload binding, single-use, expiry."""

import pytest

from approvals.approval_manager import (
    APPROVED,
    EXECUTED,
    EXPIRED,
    PENDING,
    REJECTED,
    ApprovalExpiredError,
    ApprovalManager,
    ApprovalNotFoundError,
    ApprovalPermissionError,
    InvalidApprovalStateError,
)
from database.models import Actor

BOB = Actor("EMP102", "employee")
CAROL = Actor("EMP103", "employee")
ARGS = {"leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07"}


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_create_pending_preview_and_hash():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    assert req.status == PENDING
    preview = req.preview()
    assert preview["tool_name"] == "submit_leave_request"
    assert preview["requested_by"] == "EMP102"
    assert preview["arguments"] == ARGS
    assert "submit_leave_request" in preview["summary"]
    assert len(req.token) >= 20


def test_approve_then_consume_exactly_once():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    assert mgr.approve(req.token, BOB).status == APPROVED
    done = mgr.consume_for_execution(req.token, BOB)
    assert done.status == EXECUTED
    assert done.arguments == ARGS
    with pytest.raises(InvalidApprovalStateError):
        mgr.consume_for_execution(req.token, BOB)  # single-use
    with pytest.raises(InvalidApprovalStateError):
        mgr.approve(req.token, BOB)


def test_consume_before_approve_rejected():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    with pytest.raises(InvalidApprovalStateError):
        mgr.consume_for_execution(req.token, BOB)


def test_double_approve_rejected():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    mgr.approve(req.token, BOB)
    with pytest.raises(InvalidApprovalStateError):
        mgr.approve(req.token, BOB)


def test_reject_is_terminal_and_never_executable():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    assert mgr.reject(req.token, BOB).status == REJECTED
    with pytest.raises(InvalidApprovalStateError):
        mgr.approve(req.token, BOB)
    with pytest.raises(InvalidApprovalStateError):
        mgr.consume_for_execution(req.token, BOB)


def test_other_employee_cannot_approve_or_reject():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    with pytest.raises(ApprovalPermissionError):
        mgr.approve(req.token, CAROL)
    with pytest.raises(ApprovalPermissionError):
        mgr.reject(req.token, CAROL)
    assert mgr.get(req.token).status == PENDING  # unchanged


def test_unknown_token():
    mgr = ApprovalManager()
    with pytest.raises(ApprovalNotFoundError):
        mgr.approve("no-such-token", BOB)


def test_expired_pending_cannot_be_approved():
    clock = FakeClock()
    mgr = ApprovalManager(ttl_seconds=60, clock=clock)
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    clock.now += 61
    with pytest.raises(ApprovalExpiredError):
        mgr.approve(req.token, BOB)
    assert mgr.get(req.token).status == EXPIRED
    assert mgr.pending_previews() == []


def test_tampered_payload_invalidates_approval():
    mgr = ApprovalManager()
    req = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    req.arguments["end_date"] = "2027-12-31"  # mutate payload after creation
    with pytest.raises(InvalidApprovalStateError, match="payload has changed"):
        mgr.approve(req.token, BOB)


def test_tokens_are_unique_per_request():
    mgr = ApprovalManager()
    a = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    b = mgr.create_pending(BOB, "submit_leave_request", dict(ARGS))
    assert a.token != b.token
    assert len(mgr.pending_previews()) == 2
