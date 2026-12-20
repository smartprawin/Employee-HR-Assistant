"""Agent tests (Phase 5) with a mocked LLM — no Ollama required.

FakeLLM plays scripted ChatResponses; FakeToolCaller stands in for the MCP
client with a discovered registry. Covers: native tool_calls, the
qwen2.5-coder content-JSON adapter, the structured-output adapter,
hallucinated-tool rejection, session identity pinning, write gating,
graceful LLM/tool failures, and multi-turn context.
"""

import json

import httpx
import pytest

from agent.conversation_manager import ConversationManager
from agent.hr_agent import HRAgent
from agent.llm_client import (
    ChatResponse,
    LLMConnectionError,
    OllamaClient,
    ToolCallRequest,
)
from agent.tool_selector import ToolSelector, to_ollama_tools
from config.model_config import OllamaConfig
from database.models import Actor
from mcp_client.tool_discovery import DiscoveredTool, ToolRegistry
from mcp_client.tool_executor import ToolResult
from mcp.types import ToolAnnotations


def _registry():
    def t(name, props, read_only=True):
        return DiscoveredTool(
            name=name, description=f"{name} description",
            input_schema={"type": "object", "properties": props,
                          "required": list(props)[:1]},
            annotations=ToolAnnotations(readOnlyHint=read_only),
        )
    return ToolRegistry([
        t("get_leave_balance", {"employee_id": {"type": "string"}, "leave_type": {"type": "string"}}),
        t("get_employee_details", {"employee_id": {"type": "string"}}),
        t("submit_leave_request",
          {"leave_type": {"type": "string"}, "start_date": {"type": "string"}, "end_date": {"type": "string"}},
          read_only=False),
    ])


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls: list[dict] = []

    def chat(self, messages, tools=None, format_json=False):
        self.calls.append({"messages": messages, "tools": tools, "format_json": format_json})
        if not self.responses:
            raise AssertionError("FakeLLM ran out of scripted responses")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeToolCaller:
    def __init__(self, registry=None, result=None):
        self.registry = registry or _registry()
        self.result = result
        self.calls: list[tuple[str, dict]] = []

    def discover_tools(self, refresh=False):
        return self.registry

    def call_tool(self, name, arguments=None):
        self.calls.append((name, dict(arguments or {})))
        if callable(self.result):
            return self.result(name, arguments or {})
        return self.result or ToolResult(
            tool_name=name, success=True,
            data={"success": True, "available_leave": 8},
        )


BOB = Actor("EMP102", "employee")
ALICE = Actor("EMP101", "manager")


def _agent(llm, caller, actor=BOB, **kw):
    return HRAgent(llm=llm, tool_caller=caller, actor=actor, **kw)


# -- tool selector -----------------------------------------------------------

def test_selector_native_tool_calls():
    llm = FakeLLM([ChatResponse(tool_calls=[
        ToolCallRequest("get_leave_balance", {"employee_id": "EMP102", "leave_type": "Casual Leave", "junk": 1}),
    ])])
    sel = ToolSelector(llm).select([{"role": "user", "content": "balance?"}], _registry())
    assert sel.source == "native"
    assert sel.tool_call.name == "get_leave_balance"
    assert "junk" not in sel.tool_call.arguments  # sanitized to schema


def test_selector_content_json_adapter_qwen_coder_style():
    content = json.dumps({"name": "get_leave_balance",
                          "arguments": {"employee_id": "EMP101", "leave_type": "Casual Leave"}})
    llm = FakeLLM([ChatResponse(content=content)])
    sel = ToolSelector(llm).select([{"role": "user", "content": "balance?"}], _registry())
    assert sel.source == "content_json"
    assert sel.tool_call.arguments["leave_type"] == "Casual Leave"


def test_selector_hallucinated_tool_falls_back_to_structured_adapter():
    bad = json.dumps({"name": "CasualLeaveChecker", "arguments": {"employeeId": "EMP101"}})
    good = json.dumps({"tool_name": "get_leave_balance",
                       "arguments": {"employee_id": "EMP101", "leave_type": "Sick Leave"}})
    llm = FakeLLM([ChatResponse(content=bad), ChatResponse(content=good)])
    sel = ToolSelector(llm).select([{"role": "user", "content": "balance?"}], _registry())
    assert sel.source == "structured_adapter"
    assert sel.tool_call.name == "get_leave_balance"
    assert llm.calls[1]["format_json"] is True


def test_selector_prose_answer_is_direct():
    # Prose is verified by the structured adapter (null tool) before acceptance.
    llm = FakeLLM([
        ChatResponse(content="Hello! I can help with HR questions."),
        ChatResponse(content=json.dumps({"tool_name": None, "arguments": {}})),
    ])
    sel = ToolSelector(llm).select([{"role": "user", "content": "hi"}], _registry())
    assert sel.tool_call is None
    assert sel.direct_content.startswith("Hello")
    assert llm.calls[1]["format_json"] is True


def test_selector_prose_hallucination_corrected_by_adapter():
    # Regression (live smoke): coder model answered a follow-up in prose with
    # an invented number instead of calling a tool; adapter catches it.
    llm = FakeLLM([
        ChatResponse(content="You have 6 sick leaves available."),
        ChatResponse(content=json.dumps({
            "tool_name": "get_leave_balance",
            "arguments": {"employee_id": "EMP101", "leave_type": "Sick Leave"},
        })),
    ])
    sel = ToolSelector(llm).select([{"role": "user", "content": "and sick?"}], _registry())
    assert sel.source == "structured_adapter"
    assert sel.tool_call.name == "get_leave_balance"
    assert sel.tool_call.arguments["leave_type"] == "Sick Leave"


def test_selector_adapter_null_tool_and_invalid_json():
    llm = FakeLLM([ChatResponse(content=""), ChatResponse(content=json.dumps({"tool_name": None, "arguments": {}}))])
    sel = ToolSelector(llm).select([{"role": "user", "content": "?"}], _registry())
    assert sel.tool_call is None


def test_ollama_tools_enrich_leave_type_enum():
    tools = {t["function"]["name"]: t for t in to_ollama_tools(_registry())}
    props = tools["get_leave_balance"]["function"]["parameters"]["properties"]
    assert props["leave_type"]["enum"] == ["Casual Leave", "Sick Leave", "Earned Leave", "Maternity Leave"]
    assert "submit_leave_request" in tools


# -- hr agent ----------------------------------------------------------------

def test_agent_balance_happy_path_pins_session_identity():
    # LLM supplies a spoofed employee_id; agent must pin to session actor.
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest(
            "get_leave_balance", {"employee_id": "EMP999", "leave_type": "Casual Leave"})]),
        ChatResponse(content="You have 8 Casual Leave days available."),
    ])
    caller = FakeToolCaller()
    resp = _agent(llm, caller, actor=BOB).ask("How many casual leaves do I have?")
    assert resp.success is True
    assert resp.tool_used == "get_leave_balance"
    assert "8 Casual" in resp.answer
    assert caller.calls == [("get_leave_balance", {"employee_id": "EMP102", "leave_type": "Casual Leave"})]


def test_agent_manager_may_query_other_employee():
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("get_leave_balance", {"employee_id": "EMP103"})]),
        ChatResponse(content="Carol has leave."),
    ])
    caller = FakeToolCaller()
    _agent(llm, caller, actor=ALICE).ask("Show Carol's balance")
    assert caller.calls[0][1]["employee_id"] == "EMP103"


def test_agent_manager_without_id_defaults_to_self():
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("get_leave_balance", {})]),
        ChatResponse(content="Alice has leave."),
    ])
    caller = FakeToolCaller()
    _agent(llm, caller, actor=ALICE).ask("my balance?")
    assert caller.calls[0][1]["employee_id"] == "EMP101"


def test_agent_write_creates_pending_approval_not_executed():
    llm = FakeLLM([ChatResponse(tool_calls=[ToolCallRequest(
        "submit_leave_request",
        {"leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07"})])])
    caller = FakeToolCaller()
    agent = _agent(llm, caller, actor=BOB)
    resp = agent.ask("Apply for leave Jan 5 to Jan 7")
    assert resp.success is False
    assert resp.status == "pending_approval"
    assert resp.tool_result.error_type == "ApprovalRequired"
    assert resp.approval_token
    assert resp.approval_preview["arguments"]["leave_type"] == "Casual Leave"
    assert "Nothing has been executed" in resp.answer
    assert caller.calls == []
    assert [p["token"] for p in agent.pending_approvals()] == [resp.approval_token]


def test_agent_approve_executes_exactly_once():
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest(
            "submit_leave_request",
            {"leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07"})]),
        ChatResponse(content="Leave submitted. Request ID 42, status PENDING."),
    ])
    caller = FakeToolCaller(result=lambda n, a: ToolResult(
        tool_name=n, success=True, data={"success": True, "status": "PENDING", "request_id": 42}))
    agent = _agent(llm, caller, actor=BOB)
    pending = agent.ask("Apply for leave Jan 5 to Jan 7")
    assert caller.calls == []

    approved = agent.approve_approval(pending.approval_token)
    assert approved.success is True
    assert approved.tool_used == "submit_leave_request"
    assert "PENDING" in approved.answer
    assert caller.calls == [("submit_leave_request",
                             {"leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07"})]

    # Single-use: approving again must fail gracefully and NOT re-execute.
    again = agent.approve_approval(pending.approval_token)
    assert again.success is False
    assert len(caller.calls) == 1


def test_agent_reject_never_executes():
    llm = FakeLLM([ChatResponse(tool_calls=[ToolCallRequest(
        "submit_leave_request",
        {"leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07"})])])
    caller = FakeToolCaller()
    agent = _agent(llm, caller, actor=BOB)
    pending = agent.ask("Apply for leave")
    rejected = agent.reject_approval(pending.approval_token)
    assert rejected.status == "rejected"
    assert "NOT executed" in rejected.answer
    assert caller.calls == []

    # Approving after reject fails gracefully, still no execution.
    late = agent.approve_approval(pending.approval_token)
    assert late.success is False
    assert caller.calls == []


def test_agent_approve_unknown_token_graceful():
    agent = _agent(FakeLLM([]), FakeToolCaller(), actor=BOB)
    resp = agent.approve_approval("bogus-token")
    assert resp.success is False
    assert "Nothing was executed" in resp.answer


def test_agent_write_executed_when_allow_writes():
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest(
            "submit_leave_request",
            {"leave_type": "Casual Leave", "start_date": "2027-01-05", "end_date": "2027-01-07"})]),
        ChatResponse(content="Leave request submitted, status PENDING."),
    ])
    caller = FakeToolCaller(result=lambda n, a: ToolResult(
        tool_name=n, success=True, data={"success": True, "status": "PENDING", "request_id": 7}))
    resp = _agent(llm, caller, actor=BOB, allow_writes=True).ask("Apply for leave")
    assert resp.success is True
    assert caller.calls and caller.calls[0][0] == "submit_leave_request"
    assert "PENDING" in resp.answer


def test_agent_tool_failure_reported_honestly():
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("get_employee_details", {"employee_id": "EMP103"})]),
        ChatResponse(content="I couldn't access that employee's information."),
    ])
    caller = FakeToolCaller(result=lambda n, a: ToolResult(
        tool_name=n, success=False,
        data={"success": False, "error": "denied", "error_type": "PermissionDeniedError"},
        error="denied", error_type="PermissionDeniedError"))
    resp = _agent(llm, caller, actor=BOB).ask("Show EMP103's details")
    assert resp.success is False
    assert "couldn't" in resp.answer


def test_agent_llm_down_after_tool_uses_deterministic_fallback():
    llm = FakeLLM([
        ChatResponse(tool_calls=[ToolCallRequest("get_leave_balance", {"employee_id": "EMP102"})]),
        LLMConnectionError("Ollama is down"),
    ])
    resp = _agent(llm, FakeToolCaller(), actor=BOB).ask("balance?")
    assert resp.success is True
    assert "available_leave=8" in resp.answer


def test_agent_llm_connection_error_is_graceful():
    llm = FakeLLM([LLMConnectionError("Could not reach Ollama")])
    caller = FakeToolCaller()
    resp = _agent(llm, caller, actor=BOB).ask("balance?")
    assert resp.success is False
    assert "unavailable" in resp.answer
    assert caller.calls == []


def test_agent_unknown_tool_never_executed():
    llm = FakeLLM([
        ChatResponse(content=json.dumps({"name": "invented_tool", "arguments": {}})),
        ChatResponse(content=json.dumps({"tool_name": "invented_tool", "arguments": {}})),
    ])
    caller = FakeToolCaller()
    resp = _agent(llm, caller, actor=BOB).ask("do a thing")
    assert caller.calls == []
    assert resp.tool_used is None


def test_agent_multi_turn_context_and_reset():
    null_tool = json.dumps({"tool_name": None, "arguments": {}})
    llm = FakeLLM([
        ChatResponse(content="Answer one."),
        ChatResponse(content=null_tool),  # adapter verification, ask 1
        ChatResponse(content="Answer two."),
        ChatResponse(content=null_tool),  # adapter verification, ask 2
    ])
    agent = _agent(llm, FakeToolCaller(), actor=BOB)
    agent.ask("first question")
    agent.ask("follow-up question")
    second_messages = llm.calls[2]["messages"]  # native attempt of ask 2
    contents = [m["content"] for m in second_messages]
    assert any("first question" in c for c in contents)
    assert any("Answer one." in c for c in contents)

    agent.reset_conversation()
    assert len(agent.conversation) == 0


def test_agent_empty_query():
    resp = _agent(FakeLLM([]), FakeToolCaller()).ask("  ")
    assert resp.success is False


# -- conversation manager ------------------------------------------------------

def test_conversation_history_trimming():
    cm = ConversationManager(max_turns=2)
    for i in range(4):
        cm.add_user(f"q{i}")
        cm.add_assistant(f"a{i}")
    msgs = cm.history_messages()
    contents = [m["content"] for m in msgs]
    assert contents == ["q2", "a2", "q3", "a3"]


# -- llm client (mock transport) ----------------------------------------------

def _ollama_client(handler):
    return OllamaClient(config=OllamaConfig(model="test-model"), transport=httpx.MockTransport(handler))


def test_llm_client_parses_native_tool_calls():
    def handler(request):
        payload = json.loads(request.content)
        assert payload["model"] == "test-model"
        assert payload["tools"]
        # Phase 7 timeout fix: model stays loaded, output capped.
        assert payload["keep_alive"] == "24h"
        assert payload["options"]["num_predict"] == 512
        return httpx.Response(200, json={"message": {
            "content": "",
            "tool_calls": [{"function": {"name": "get_leave_balance",
                                          "arguments": {"employee_id": "EMP101"}}}],
        }})
    resp = _ollama_client(handler).chat([{"role": "user", "content": "x"}], tools=[{"type": "function", "function": {"name": "get_leave_balance"}}])
    assert resp.tool_calls[0].name == "get_leave_balance"
    assert resp.tool_calls[0].arguments == {"employee_id": "EMP101"}


def test_llm_client_http_error_raises_connection_error():
    client = _ollama_client(lambda req: httpx.Response(500, text="boom"))
    with pytest.raises(LLMConnectionError, match="HTTP 500"):
        client.chat([{"role": "user", "content": "x"}])


def test_llm_client_unreachable_raises_connection_error():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)
    with pytest.raises(LLMConnectionError, match="Could not reach Ollama"):
        _ollama_client(handler).chat([{"role": "user", "content": "x"}])


def test_llm_client_health():
    ok = _ollama_client(lambda req: httpx.Response(200, json={"models": []}))
    assert ok.health() is True

    def boom(request):
        raise httpx.ConnectError("refused", request=request)
    assert _ollama_client(boom).health() is False


def test_llm_client_warm_up():
    ok = _ollama_client(lambda req: httpx.Response(200, json={"message": {"content": "hi"}}))
    assert ok.warm_up() is True

    def boom(request):
        raise httpx.ConnectError("refused", request=request)
    assert _ollama_client(boom).warm_up() is False


def test_model_config_defaults_avoid_cold_timeouts():
    cfg = OllamaConfig()
    assert cfg.timeout_seconds == 300.0
    assert cfg.keep_alive == "24h"
    assert cfg.max_output_tokens == 512


def test_model_config_from_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:9999/")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:latest")
    monkeypatch.setenv("OLLAMA_TIMEOUT_SECONDS", "45")
    cfg = OllamaConfig.from_env()
    assert cfg.base_url == "http://localhost:9999"  # trailing slash stripped
    assert cfg.model == "llama3.2:latest"
    assert cfg.timeout_seconds == 45.0
