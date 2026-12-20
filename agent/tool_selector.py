"""LLM tool selection (Phase 5): dynamic, validated, model-tag tolerant.

Selection cascade (first success wins), because local model tags differ:

1. Native tool calling — Ollama `tools` parameter; parse structured
   `message.tool_calls` (verified working on llama3.2:latest).
2. Content-JSON adapter — some tags (verified: qwen2.5-coder:latest, the
   configured default) emit the tool call as a JSON object in message
   content instead of tool_calls. Parsed and validated the same way.
3. Structured-output adapter — `format=json` request that must return
   {"tool_name": ..., "arguments": {...}} chosen from the discovered
   definitions.

Every candidate is validated against the dynamically discovered registry:
unknown tool names (a real hallucination mode of small local models) and
arguments outside the discovered schema are rejected, never executed.
If the model simply answers (prose, no tool attempt), that direct answer
is returned and no further calls are made.

Verified locally 2026-12-20 against Ollama 0.31.1 (see config/model_config.py).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from agent.llm_client import LLMError, OllamaClient, ToolCallRequest
from agent.prompt_templates import build_tool_selection_prompt
from config.settings import LEAVE_TYPES
from mcp_client.tool_discovery import ToolRegistry


@dataclass
class ToolSelection:
    tool_call: ToolCallRequest | None = None
    direct_content: str | None = None  # model's prose answer when no tool fits
    source: str = "none"  # native | content_json | structured_adapter | none


def to_ollama_tools(registry: ToolRegistry) -> list[dict]:
    """Convert discovered tools to Ollama's function-calling format.

    Presentation-layer enrichment only: a `leave_type` property gets the
    canonical enum (verified necessary — qwen2.5-coder otherwise emitted
    "casual"). Tool discovery/execution remain fully dynamic.
    """
    tools: list[dict] = []
    for tool in registry.all():
        schema = dict(tool.input_schema or {})
        props = schema.get("properties") or {}
        if "leave_type" in props:
            props = dict(props)
            props["leave_type"] = {**props["leave_type"], "enum": list(LEAVE_TYPES)}
            schema = {**schema, "properties": props}
        tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": schema,
            },
        })
    return tools


def _extract_json_object(text: str) -> dict | None:
    """First JSON object in text (models often wrap calls in fences/prose)."""
    if not text:
        return None
    text = text.strip()
    candidates = [text]
    match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if match:
        candidates.append(match.group(1))
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _candidate_from_obj(obj: dict) -> ToolCallRequest | None:
    name = obj.get("tool_name") or obj.get("tool") or obj.get("name")
    args = obj.get("arguments") or obj.get("args") or obj.get("parameters") or {}
    if not name or not isinstance(name, str):
        return None
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return None
    if not isinstance(args, dict):
        return None
    return ToolCallRequest(name=name, arguments=args)


class ToolSelector:
    """Selects (and validates) a tool call for a conversation via the LLM."""

    def __init__(self, llm: OllamaClient):
        self.llm = llm

    def validate(self, call: ToolCallRequest, registry: ToolRegistry) -> ToolCallRequest | None:
        """Return a sanitized call, or None if the tool/args are invalid.

        - tool name must exist in the discovered registry;
        - arguments are restricted to the discovered schema properties
          (when the schema declares any), dropping hallucinated extras.
        """
        tool = registry.get(call.name)
        if tool is None:
            return None
        props = (tool.input_schema or {}).get("properties") or {}
        args = dict(call.arguments)
        if props:
            args = {k: v for k, v in args.items() if k in props}
        return ToolCallRequest(name=call.name, arguments=args)

    def _structured_adapter(self, messages: list[dict], registry: ToolRegistry) -> ToolSelection:
        adapter_messages = [
            {"role": "system", "content": build_tool_selection_prompt(registry.as_definitions())},
            *messages,
        ]
        response = self.llm.chat(adapter_messages, format_json=True)
        obj = _extract_json_object(response.content)
        if obj is None or obj.get("tool_name") is None:
            return ToolSelection(direct_content=response.content or None, source="none")
        candidate = _candidate_from_obj(obj)
        if candidate is None:
            return ToolSelection(direct_content=response.content or None, source="none")
        valid = self.validate(candidate, registry)
        if valid is None:
            return ToolSelection(direct_content=None, source="none")
        return ToolSelection(tool_call=valid, source="structured_adapter")

    def select(self, messages: list[dict], registry: ToolRegistry) -> ToolSelection:
        """Run the selection cascade. Raises LLMError on transport failure."""
        # 1) Native tool calling.
        response = self.llm.chat(messages, tools=to_ollama_tools(registry))
        for call in response.tool_calls:
            valid = self.validate(call, registry)
            if valid is not None:
                return ToolSelection(tool_call=valid, source="native")

        # 2) Content-JSON adapter (qwen2.5-coder style tool calls).
        obj = _extract_json_object(response.content)
        looks_like_tool_attempt = bool(
            obj and ({"name", "tool", "tool_name"} & set(obj.keys()))
        )
        if obj is not None and looks_like_tool_attempt:
            candidate = _candidate_from_obj(obj)
            if candidate is not None:
                valid = self.validate(candidate, registry)
                if valid is not None:
                    return ToolSelection(tool_call=valid, source="content_json")
            # Invalid tool attempt -> structured adapter as last resort.
            return self._structured_adapter(messages, registry)

        # Model answered in prose without a tool. Do NOT trust this blindly:
        # live testing showed qwen2.5-coder hallucinating HR facts in prose
        # (e.g. inventing a sick-leave count on a follow-up) instead of
        # calling tools. Verify with the structured adapter first; only if
        # it also chooses no tool is the prose accepted as a direct answer.
        if response.content and response.content.strip():
            adapted = self._structured_adapter(messages, registry)
            if adapted.tool_call is not None:
                return adapted
            return ToolSelection(direct_content=response.content, source="none")

        # Empty response: give the structured adapter a chance.
        return self._structured_adapter(messages, registry)
