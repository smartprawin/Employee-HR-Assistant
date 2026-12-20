"""HR agent orchestration (Phase 5).

Flow per question: build messages (system prompt + conversation history) ->
LLM selects a tool dynamically (agent/tool_selector.py) -> agent injects
the session identity and executes via the MCP client -> LLM turns the
structured result into a natural-language answer. Tool failures are always
surfaced honestly; if the LLM is unreachable at any step the agent returns
a graceful message (with deterministic facts from the tool result when one
was obtained) instead of raising.

Write tools (Phase 6): never auto-executed. The agent creates a pending,
payload-bound approval (approvals/ApprovalManager) and returns its preview
with `status="pending_approval"`; only an explicit human `approve_approval`
call by the same authenticated actor (the Phase 7 UI buttons) executes the
tool — exactly once. `reject_approval` guarantees nothing runs.
`allow_writes=True` remains as a dev/test shortcut that auto-approves.

Run one-shot against a live Ollama + MCP server:
    python -m agent.hr_agent "How many casual leaves do I have?"
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass

from agent.conversation_manager import ConversationManager
from approvals.approval_manager import ApprovalError, ApprovalManager
from agent.llm_client import LLMError, OllamaClient
from agent.prompt_templates import build_system_prompt, build_tool_result_message
from agent.tool_selector import ToolSelector
from config.model_config import OllamaConfig
from config.settings import Settings
from database.models import Actor
from mcp_client.client import MCPClientConfig, SyncMCPClient
from mcp_client.tool_discovery import ToolRegistry
from mcp_client.tool_executor import ToolResult


@dataclass
class AgentResponse:
    answer: str
    success: bool = True
    tool_used: str | None = None
    tool_result: ToolResult | None = None
    selection_source: str = "none"
    # Phase 6 approval state: "completed" | "pending_approval" | "rejected" | "failed"
    status: str = "completed"
    approval_token: str | None = None
    approval_preview: dict | None = None

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "answer": self.answer,
            "tool_used": self.tool_used,
            "selection_source": self.selection_source,
            "status": self.status,
            "approval_token": self.approval_token,
            "approval_preview": self.approval_preview,
            "tool_result": self.tool_result.to_dict() if self.tool_result else None,
        }


class HRAgent:
    """Conversational HR agent over Ollama + MCP tools.

    Args:
        llm: OllamaClient (or a duck-typed fake with chat()).
        tool_caller: SyncMCPClient (or a fake with discover_tools/call_tool).
        actor: authenticated session identity. employee_id arguments from
            the LLM are pinned to this actor for `employee` role users
            (managers/HR admins may query others; the server RBAC decides).
        allow_writes: dev/test shortcut — auto-approve write tools instead
            of creating pending approvals. Default False (Phase 6 flow).
        approval_manager: ApprovalManager instance (injectable for tests/UI).
    """

    def __init__(
        self,
        llm,
        tool_caller,
        actor: Actor,
        conversation: ConversationManager | None = None,
        allow_writes: bool = False,
        approval_manager: ApprovalManager | None = None,
        execution_logger=None,
    ):
        self.llm = llm
        self.tool_caller = tool_caller
        self.actor = actor
        # NOTE: `is not None` checks, not `or` — ConversationManager and
        # ApprovalManager define __len__, so empty instances are falsy and
        # would be silently replaced (Phase 8 e2e caught this).
        self.conversation = conversation if conversation is not None else ConversationManager()
        self.allow_writes = allow_writes
        self.approval_manager = approval_manager if approval_manager is not None else ApprovalManager()
        self.execution_logger = execution_logger  # monitoring.ExecutionLogger | None
        self.selector = ToolSelector(llm)
        self._registry: ToolRegistry | None = None

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        ollama_config: OllamaConfig | None = None,
        mcp_client: SyncMCPClient | None = None,
    ) -> "HRAgent":
        return cls(
            llm=OllamaClient(config=ollama_config),
            tool_caller=mcp_client or SyncMCPClient(
                config=MCPClientConfig.from_settings(settings)
            ),
            actor=settings.actor(),
        )

    # -- lifecycle (delegates to the MCP client when it supports it) -------

    def __enter__(self) -> "HRAgent":
        if hasattr(self.tool_caller, "__enter__"):
            self.tool_caller.__enter__()
        # Pre-load the model so the first question doesn't hit a cold-load
        # timeout (Phase 7 live issue). Best-effort only.
        warm_up = getattr(self.llm, "warm_up", None)
        if callable(warm_up):
            try:
                warm_up()
            except Exception:
                pass
        return self

    def __exit__(self, *exc) -> None:
        if hasattr(self.tool_caller, "__exit__"):
            self.tool_caller.__exit__(*exc)

    def reset_conversation(self) -> None:
        self.conversation.clear()

    # -- identity handling --------------------------------------------------

    def _inject_identity(self, tool_name: str, arguments: dict, registry: ToolRegistry) -> dict:
        """Pin employee_id to the session actor (see class docstring)."""
        tool = registry.get(tool_name)
        if tool is None:
            return arguments
        props = (tool.input_schema or {}).get("properties") or {}
        if "employee_id" not in props:
            return arguments
        args = dict(arguments)
        if self.actor.role == "employee" or not args.get("employee_id"):
            args["employee_id"] = self.actor.employee_id
        return args

    # -- fallback answer ----------------------------------------------------

    @staticmethod
    def _fallback_answer(result: ToolResult) -> str:
        """Deterministic answer from a tool result when the LLM is unavailable."""
        prefix = f"Tool '{result.tool_name}' result: "
        data = result.data or {}
        if not result.success:
            return prefix + f"the operation failed ({result.error_type or 'error'}: {result.error or 'no details'})."
        facts = {k: v for k, v in data.items() if k not in ("success", "tool")}
        if not facts:
            return prefix + "completed successfully with no details."
        rendered = ", ".join(f"{k}={v!r}" for k, v in facts.items())
        return prefix + rendered + "."

    # -- main entry point ---------------------------------------------------

    def _log_execution(self, action: str, query, resp: AgentResponse | None,
                       duration_ms: float, error: Exception | None = None) -> None:
        """Best-effort structured log (Phase 8); never breaks the request."""
        if self.execution_logger is None:
            return
        detail = None
        if resp is not None:
            detail = {
                "selection_source": resp.selection_source,
                "tool_error_type": resp.tool_result.error_type if resp.tool_result else None,
                "approval_status": resp.status,
            }
        elif error is not None:
            detail = {"exception_type": type(error).__name__, "error": str(error)}
        self.execution_logger.log({
            "actor": self.actor.employee_id,
            "action": action,
            "query": (query or "")[:200] or None,
            "tool": resp.tool_used if resp else None,
            "success": resp.success if resp else False,
            "status": resp.status if resp else "failed",
            "duration_ms": round(duration_ms),
            "detail": detail,
        })

    def ask(self, query: str) -> AgentResponse:
        start = time.monotonic()
        try:
            resp = self._ask_impl(query)
        except Exception as exc:
            self._log_execution("chat", query, None, (time.monotonic() - start) * 1000, error=exc)
            raise
        self._log_execution("chat", query, resp, (time.monotonic() - start) * 1000)
        return resp

    def _ask_impl(self, query: str) -> AgentResponse:
        query = (query or "").strip()
        if not query:
            return AgentResponse(answer="Please ask a question.", success=False)
        self.conversation.add_user(query)

        # Discover tools dynamically (cached by the MCP client).
        try:
            registry = self.tool_caller.discover_tools()
        except Exception as exc:
            answer = (
                "I couldn't reach the HR tools service, so I can't answer that yet. "
                f"({type(exc).__name__}: {exc})"
            )
            self.conversation.add_assistant(answer)
            return AgentResponse(answer=answer, success=False)

        messages = [
            {"role": "system", "content": build_system_prompt(
                employee_id=self.actor.employee_id,
                employee_role=self.actor.role,
            )},
            *self.conversation.history_messages(),
        ]

        # Select a tool (or get a direct answer).
        try:
            selection = self.selector.select(messages, registry)
        except LLMError as exc:
            answer = (
                "The AI service is unavailable right now, so I can't process that question. "
                f"({exc})"
            )
            self.conversation.add_assistant(answer)
            return AgentResponse(answer=answer, success=False)

        if selection.tool_call is None:
            answer = selection.direct_content or (
                "I couldn't determine how to answer that. "
                "Could you rephrase, or ask about leave balances, employees, or HR policies?"
            )
            self.conversation.add_assistant(answer)
            return AgentResponse(
                answer=answer, success=selection.direct_content is not None,
                selection_source=selection.source,
            )

        call = selection.tool_call
        arguments = self._inject_identity(call.name, call.arguments, registry)

        # Write gate (Phase 6): create a pending approval, do NOT execute.
        if registry.is_write_tool(call.name):
            if self.allow_writes:  # dev/test shortcut: approve + consume now
                req = self.approval_manager.create_pending(self.actor, call.name, arguments)
                self.approval_manager.approve(req.token, self.actor)
                self.approval_manager.consume_for_execution(req.token, self.actor)
                return self._execute_and_answer(
                    call.name, arguments, selection.source, messages)
            req = self.approval_manager.create_pending(self.actor, call.name, arguments)
            preview = req.preview()
            answer = (
                "This is a write operation and needs your approval before it runs.\n"
                f"Preview: {preview['summary']}\n"
                f"Requested by: {preview['requested_by']} | "
                f"Expires in {preview['expires_in_seconds']:.0f}s\n"
                "Nothing has been executed yet. Approve or reject this request to continue "
                f"(approval token: {req.token})."
            )
            blocked = ToolResult(
                tool_name=call.name, success=False, data=None,
                error="Approval required before executing write operations.",
                error_type="ApprovalRequired",
            )
            self.conversation.add_assistant(answer)
            return AgentResponse(
                answer=answer, success=False, status="pending_approval",
                approval_token=req.token, approval_preview=preview,
                tool_used=call.name, tool_result=blocked,
                selection_source=selection.source,
            )

        return self._execute_and_answer(call.name, arguments, selection.source, messages)

    # -- Phase 6: human approval actions (called by UI, never by LLM) -----------

    def pending_approvals(self) -> list[dict]:
        return self.approval_manager.pending_previews()

    def _execute_and_answer(
        self, tool_name: str, arguments: dict, selection_source: str, messages: list[dict]
    ) -> AgentResponse:
        result = self.tool_caller.call_tool(tool_name, arguments)
        result_data = result.data or {}
        self.conversation.add_tool_turn(
            tool_name, arguments, result.success, json.dumps(result_data)[:500],
        )
        answer_messages = [
            *messages,
            {"role": "user", "content": build_tool_result_message(tool_name, result_data)},
        ]
        try:
            reply = self.llm.chat(answer_messages)
            answer = (reply.content or "").strip() or self._fallback_answer(result)
        except LLMError:
            answer = self._fallback_answer(result)
        self.conversation.add_assistant(answer)
        return AgentResponse(
            answer=answer, success=result.success, tool_used=tool_name,
            tool_result=result, selection_source=selection_source,
        )

    def _approval_error_response(self, action: str, token: str, exc: ApprovalError) -> AgentResponse:
        answer = f"Could not {action}: {exc} Nothing was executed."
        self.conversation.add_assistant(answer)
        return AgentResponse(
            answer=answer, success=False, status="failed",
            approval_token=token or None,
        )

    def approve_approval(self, token: str) -> AgentResponse:
        """Human approval by the session actor; executes the write exactly once."""
        try:
            self.approval_manager.approve(token, self.actor)
            req = self.approval_manager.consume_for_execution(token, self.actor)
        except ApprovalError as exc:
            return self._approval_error_response("approve", token, exc)
        messages = [
            {"role": "system", "content": build_system_prompt(
                employee_id=self.actor.employee_id, employee_role=self.actor.role)},
            *self.conversation.history_messages(),
        ]
        resp = self._execute_and_answer(req.tool_name, dict(req.arguments), "approved", messages)
        self._log_execution("approve", None, resp, 0)
        return resp

    def reject_approval(self, token: str) -> AgentResponse:
        """Human rejection by the session actor; guarantees no execution."""
        try:
            req = self.approval_manager.reject(token, self.actor)
        except ApprovalError as exc:
            return self._approval_error_response("reject", token, exc)
        answer = (
            f"Rejected. '{req.tool_name}({json.dumps(req.arguments)})' was NOT executed. "
            "No leave request was submitted or changed."
        )
        self.conversation.add_assistant(answer)
        resp = AgentResponse(
            answer=answer, success=False, status="rejected",
            approval_token=token, tool_used=req.tool_name,
        )
        self._log_execution("reject", None, resp, 0)
        return resp


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    query = " ".join(argv) or "How many casual leaves do I have?"
    settings = Settings.from_env()
    agent = HRAgent.from_settings(settings)
    with agent:
        response = agent.ask(query)
    print(response.answer)
    print(f"[tool={response.tool_used} source={response.selection_source} success={response.success}]")
    return 0 if response.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
