"""Prompt templates (Phase 5).

The system prompt encodes the non-negotiable rules: HR data only from tool
results, never invent policies/numbers, identity comes from the session,
write operations need approval, failures must be reported honestly. Tool
definitions themselves always come from dynamic MCP discovery — nothing
about which tool to use is hardcoded here.
"""

from __future__ import annotations

import json

from config.settings import LEAVE_TYPES

SYSTEM_PROMPT_TEMPLATE = """You are the AI HR assistant for this company. You help employees with HR questions using the provided tools.

Rules you must always follow:
1. For any HR fact (leave balances, employee details, policies, request status), you MUST use a tool. Never state such facts from memory or guess numbers, dates, or policy terms.
2. If no tool fits the question, answer helpfully without inventing HR data, or say you cannot help with that.
3. The authenticated employee is {employee_name} (ID: {employee_id}, role: {employee_role}). Use this identity; never ask for or invent another employee ID.
4. When a tool result reports failure, explain the failure honestly. Never report success for an operation that failed.
5. Policy answers must be based only on tool results; cite the policy title returned by the tool.
6. Submitting or cancelling leave is a write operation that requires human approval. A pending approval will be shown to the employee for explicit approve/reject; never claim a write has happened unless a tool result confirms it after approval.
7. For policy questions, search first and only use policy IDs returned by the search tool. Never guess a policy ID.
{leave_type_rule}"""


def build_system_prompt(employee_id: str, employee_name: str = "", employee_role: str = "") -> str:
    leave_types = ", ".join(repr(t) for t in LEAVE_TYPES)
    return SYSTEM_PROMPT_TEMPLATE.format(
        employee_id=employee_id,
        employee_name=employee_name or employee_id,
        employee_role=employee_role or "employee",
        leave_type_rule=(
            f"8. Valid leave_type values are exactly: {leave_types}. "
            "Use one of those exact strings when a leave_type argument is needed."
        ),
    )


def build_tool_selection_prompt(tool_definitions: list[dict]) -> str:
    """Prompt for the structured-output fallback adapter (format=json)."""
    listing = "\n".join(
        f"- {d['name']}: {d.get('description', '')} "
        f"parameters={json.dumps(d.get('input_schema', {}))}"
        for d in tool_definitions
    )
    return (
        "You are a tool router for an HR assistant. Choose the single tool that best answers the user's last message, "
        "considering the conversation history.\n"
        "Respond with ONLY a JSON object, no other text:\n"
        '{"tool_name": "<tool name or null>", "arguments": {<arguments>}}\n'
        "Use tool_name=null with empty arguments if no tool is needed (general chat).\n"
        "Never invent tool names or employee IDs.\n\n"
        f"Available tools:\n{listing}"
    )


def build_tool_result_message(tool_name: str, result_data: dict) -> str:
    """User-role message carrying an executed tool's result to the LLM."""
    return (
        f"Tool '{tool_name}' was executed. Its result is:\n"
        f"{json.dumps(result_data, indent=2)}\n\n"
        "Now answer the user's original question using this result. "
        "If the result shows failure, explain why honestly and do not claim success."
    )
