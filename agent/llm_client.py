"""Ollama LLM client (Phase 5): thin sync wrapper over the /api/chat API.

Sync (httpx) by design: the agent orchestrates through the sync MCP client
facade, which suits Streamlit. Raises LLMConnectionError for expected
availability failures (server down, HTTP errors, timeouts) so the agent can
degrade gracefully instead of crashing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import httpx

from config.model_config import OllamaConfig, get_ollama_config


class LLMError(Exception):
    """Base class for expected LLM failures."""


class LLMConnectionError(LLMError):
    """Ollama is unreachable, timed out, or returned an HTTP error."""


@dataclass(frozen=True)
class ToolCallRequest:
    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class ChatResponse:
    content: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


def _parse_tool_calls(message: dict) -> list[ToolCallRequest]:
    calls: list[ToolCallRequest] = []
    for entry in message.get("tool_calls") or []:
        fn = entry.get("function") or {}
        name = fn.get("name")
        if not name:
            continue
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        if isinstance(args, dict):
            calls.append(ToolCallRequest(name=name, arguments=args))
    return calls


class OllamaClient:
    """Client for a local Ollama server (/api/chat)."""

    def __init__(self, config: OllamaConfig | None = None, transport=None):
        self.config = config or get_ollama_config()
        self._transport = transport  # httpx transport for tests (MockTransport)

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.config.base_url,
            timeout=self.config.timeout_seconds,
            transport=self._transport,
        )

    def health(self, timeout: float = 2.0) -> bool:
        """True if the Ollama server responds at all."""
        try:
            with httpx.Client(base_url=self.config.base_url, timeout=timeout,
                              transport=self._transport) as client:
                return client.get("/api/tags").status_code == 200
        except Exception:
            return False

    def warm_up(self) -> bool:
        """Load the model into memory now (with keep_alive) so the first real
        question doesn't pay the cold-load cost mid-request. Non-fatal:
        returns False if Ollama is unreachable (chat() will report it later).
        """
        try:
            self.chat([{"role": "user", "content": "hi"}])
            return True
        except LLMError:
            return False

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        format_json: bool = False,
    ) -> ChatResponse:
        """Send a chat request. `tools` uses Ollama's function-calling format;
        `format_json` requests JSON-mode output (structured-output adapter)."""
        payload: dict = {
            "model": self.config.model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.config.keep_alive,
            "options": {
                "temperature": self.config.temperature,
                "num_predict": self.config.max_output_tokens,
            },
        }
        if tools:
            payload["tools"] = tools
        if format_json:
            payload["format"] = "json"
        try:
            with self._client() as client:
                response = client.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise LLMConnectionError(
                f"Ollama request timed out after {self.config.timeout_seconds:.0f}s "
                f"(model {self.config.model!r}). The model may still be loading; try again."
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMConnectionError(
                f"Could not reach Ollama at {self.config.base_url}. "
                f"Is it running? ({type(exc).__name__}: {exc})"
            ) from exc
        if response.status_code != 200:
            raise LLMConnectionError(
                f"Ollama returned HTTP {response.status_code} for model "
                f"{self.config.model!r}: {response.text[:200]}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMError(f"Ollama returned invalid JSON: {exc}") from exc
        message = data.get("message") or {}
        return ChatResponse(
            content=message.get("content") or "",
            tool_calls=_parse_tool_calls(message),
            raw=data,
        )
