"""End-to-end tests (Phase 8): real MCP server + client + agent + approvals.

The LLM is scripted (FakeLLM) so the suite stays fast/offline; everything
else is the real stack: SyncMCPClient spawns the Phase 3 server subprocess
against an isolated seeded SQLite DB, the agent selects/executes tools,
and approval-gated writes are verified against actual DB rows.
(Live-Ollama end-to-end is covered by the manual smoke scripts per phase.)
"""

import json
import sqlite3

import pytest

from agent.hr_agent import HRAgent
from agent.llm_client import ChatResponse, ToolCallRequest
from approvals.approval_manager import ApprovalManager
from config.settings import ROOT_DIR, Settings
from database.connection import init_db
from database.models import Actor
from database.seed_data import seed
from mcp_client.client import MCPClientConfig, SyncMCPClient
from monitoring.execution_logger import ExecutionLogger
from tests.conftest import CAROL
from tests.test_agent import BOB, FakeLLM  # shared fakes/actors (EMP102 employee)


@pytest.fixture()
def e2e_env(tmp_path):
    db_path = tmp_path / "e2e.db"
    conn = init_db(db_path)
    seed(conn)
    yield db_path, conn
    conn.close()


def _settings(db_path, actor):
    return Settings(
        database_path=db_path, policies_dir=ROOT_DIR / "policies",
        hr_actor_id=actor.employee_id, hr_actor_role=actor.role,
    )


def _agent(db_path, actor, llm, manager=None, log_path=None):
    settings = _settings(db_path, actor)
    client = SyncMCPClient(config=MCPClientConfig.from_settings(settings))
    agent = HRAgent(llm=llm, tool_caller=client, actor=actor,
                    approval_manager=manager if manager is not None else ApprovalManager())
    if log_path is not None:
        agent.execution_logger = ExecutionLogger(log_path)
    return agent


def _leave_rows(conn, employee_id="EMP102"):
    return conn.execute(
        "SELECT leave_type, start_date, end_date, days, status FROM leave_requests "
        "WHERE employee_id = ? ORDER BY request_id", (employee_id,),
    ).fetchall()


def _submit_call(start="2028-01-05", end="2028-01-07"):
    return ChatResponse(tool_calls=[ToolCallRequest("submit_leave_request", {
        "leave_type": "Casual Leave", "start_date": start, "end_date": end})])


# -- happy paths ---------------------------------------------------------------

def test_e2e_leave_balance_question(e2e_env):
    db_path, _conn = e2e_env
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest(
            "get_leave_balance", {"employee_id": "EMP999", "leave_type": "Casual Leave"})]),
        ChatResponse(content="You have 10 Casual Leave days available."),
    ])
    agent = _agent(db_path, BOB, llm)
    with agent:
        resp = agent.ask("How many casual leaves do I have?")
    assert resp.success is True
    assert resp.tool_used == "get_leave_balance"
    assert resp.tool_result.data["available_leave"] == 10
    # LLM-supplied EMP999 was pinned to the session actor (and server-enforced).
    assert resp.tool_result.data["employee_id"] == "EMP102"
    assert "10 Casual" in resp.answer


def test_e2e_policy_search_with_source(e2e_env):
    db_path, _conn = e2e_env
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("search_hr_policies", {"query": "maternity leave"})]),
        ChatResponse(content="The Leave Policy covers maternity leave."),
    ])
    agent = _agent(db_path, BOB, llm)
    with agent:
        resp = agent.ask("Show me the maternity leave policy")
    assert resp.success is True
    assert resp.tool_result.data["count"] >= 1
    assert resp.tool_result.data["results"][0]["policy_id"] == "leave-policy"


def test_e2e_submit_approval_flow_writes_db_exactly_once(e2e_env):
    db_path, conn = e2e_env
    llm = FakeLLM([
        _submit_call(),
        ChatResponse(content="Submitted. Request is PENDING."),
    ])
    agent = _agent(db_path, BOB, llm)
    with agent:
        pending = agent.ask("Apply for casual leave Jan 5-7 2028")
        assert pending.status == "pending_approval"
        assert len(_leave_rows(conn)) == 2  # seed only; nothing executed yet

        approved = agent.approve_approval(pending.approval_token)
        assert approved.success is True
        rows = _leave_rows(conn)
        assert len(rows) == 3
        assert tuple(rows[-1]) == ("Casual Leave", "2028-01-05", "2028-01-07", 3, "PENDING")

        again = agent.approve_approval(pending.approval_token)
        assert again.success is False
        assert len(_leave_rows(conn)) == 3  # single-use: no duplicate


def test_e2e_reject_writes_nothing(e2e_env):
    db_path, conn = e2e_env
    llm = FakeLLM([_submit_call("2028-02-01", "2028-02-02")])
    agent = _agent(db_path, BOB, llm)
    with agent:
        pending = agent.ask("Apply for leave")
        rejected = agent.reject_approval(pending.approval_token)
        assert rejected.status == "rejected"
        assert len(_leave_rows(conn)) == 2


# -- authorization / security ----------------------------------------------------

def test_e2e_peer_lookup_pinned_and_server_rbac_denies(e2e_env):
    db_path, _conn = e2e_env
    agent = _agent(db_path, BOB, FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("get_employee_details", {"employee_id": "EMP103"})]),
        ChatResponse(content="Here are your details."),
    ]))
    with agent:
        # Direct MCP call (no agent pinning): server RBAC denies peer access.
        direct = agent.tool_caller.call_tool("get_employee_details", {"employee_id": "EMP103"})
        assert direct.success is False
        assert direct.error_type == "PermissionDeniedError"
        # Via the agent: employee_id is pinned to the session actor, so the
        # LLM-supplied EMP103 never reaches the server (no leak either way).
        resp = agent.ask("Show me EMP103's details")
        assert resp.tool_result.data["employee_id"] == "EMP102"
        assert resp.tool_result.data["name"] != "Carol Iyer"


def test_e2e_other_actor_cannot_approve_pending(e2e_env):
    db_path, conn = e2e_env
    manager = ApprovalManager()
    bob_agent = _agent(db_path, BOB, FakeLLM([_submit_call()]), manager=manager)
    carol_agent = _agent(db_path, CAROL, FakeLLM([]), manager=manager)
    with bob_agent:
        pending = bob_agent.ask("Apply for leave")
    # Carol (different session actor, shared manager) tries to approve Bob's token.
    stolen = carol_agent.approve_approval(pending.approval_token)
    assert stolen.success is False
    assert "belongs to EMP102" in stolen.answer
    assert len(_leave_rows(conn)) == 2  # nothing executed
    assert manager.get(pending.approval_token).status == "PENDING"


def test_e2e_spoofed_identity_is_pinned_and_server_enforces(e2e_env):
    # LLM tries to read EMP101's balance as Bob; both pinning and RBAC apply.
    db_path, _conn = e2e_env
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest(
            "get_leave_balance", {"employee_id": "EMP101", "leave_type": "Casual Leave"})]),
        ChatResponse(content="Here is the balance."),
    ])
    agent = _agent(db_path, BOB, llm)  # employee role -> pinned to EMP102
    with agent:
        resp = agent.ask("How many casual leaves does EMP101 have?")
    assert resp.tool_result.data["employee_id"] == "EMP102"


# -- edge cases -------------------------------------------------------------------

def test_e2e_invalid_tool_arguments_rejected_by_executor(e2e_env):
    db_path, _conn = e2e_env
    # search_hr_policies without required `query`: executor must reject
    # client-side; agent reports failure honestly, server never errors.
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("search_hr_policies", {})]),
        ChatResponse(content="I couldn't run that search because the query was missing."),
    ])
    agent = _agent(db_path, BOB, llm)
    with agent:
        resp = agent.ask("search policies")
    assert resp.success is False
    assert resp.tool_result.error_type == "ToolValidationError"


def test_e2e_unknown_policy_question_no_fabrication(e2e_env):
    db_path, _conn = e2e_env
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("search_hr_policies", {"query": "underwater basket weaving"})]),
        ChatResponse(content="No policy matches that topic."),
    ])
    agent = _agent(db_path, BOB, llm)
    with agent:
        resp = agent.ask("What is the underwater basket weaving policy?")
    assert resp.success is True
    assert resp.tool_result.data["count"] == 0  # honest empty result, nothing invented


def test_e2e_mcp_server_unavailable_is_graceful(tmp_path):
    db_path = tmp_path / "e2e.db"
    conn = init_db(db_path)
    seed(conn)
    conn.close()
    settings = _settings(db_path, BOB)
    bad_client = SyncMCPClient(config=MCPClientConfig(
        command="definitely-not-a-real-executable-hr-mcp-xyz"))
    agent = HRAgent(llm=FakeLLM([]), tool_caller=bad_client, actor=BOB)
    resp = agent.ask("How many leaves do I have?")
    assert resp.success is False
    assert "couldn't reach the HR tools" in resp.answer


def test_e2e_execution_log_written(e2e_env, tmp_path):
    db_path, _conn = e2e_env
    log_path = tmp_path / "logs" / "executions.jsonl"
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("get_leave_balance", {"employee_id": "EMP102"})]),
        ChatResponse(content="You have leave available."),
    ])
    agent = _agent(db_path, BOB, llm, log_path=log_path)
    with agent:
        agent.ask("balance?")
    records = ExecutionLogger(log_path).read_all()
    assert len(records) == 1
    rec = records[0]
    assert rec["actor"] == "EMP102"
    assert rec["action"] == "chat"
    assert rec["tool"] == "get_leave_balance"
    assert rec["success"] is True
    assert rec["detail"]["selection_source"] == "native"
