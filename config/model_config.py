"""Ollama / LLM configuration (Phase 5).

Separate from Settings (database/policies/actor) because the model config
is an agent concern. All values come from the environment (see
.env.example); the exact model tag matters — tool-calling behavior differs
per tag (see agent/tool_selector.py for the verified findings).

Verified locally 2026-12-20 (Ollama 0.31.1):
- qwen2.5-coder:latest (default): does NOT return structured tool_calls;
  it emits the tool call as JSON text in message content.
- llama3.2:latest: returns proper structured tool_calls.
The agent supports both, so either tag works via OLLAMA_MODEL.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class OllamaConfig:
    base_url: str = "http://localhost:11434"
    model: str = "qwen2.5-coder:latest"
    # CPU-only inference of a 7B model + cold load after idle can legitimately
    # take minutes; 120s proved too tight in live use (Phase 7 UI).
    timeout_seconds: float = 300.0
    temperature: float = 0.0  # deterministic tool selection
    # Keep the model resident instead of Ollama's default 5-minute unload,
    # which made the first question after idle pay a full 5.4GB reload.
    keep_alive: str = "24h"
    # Cap generation length: without this a rambling answer on CPU can run
    # past any timeout. Tool-call JSON needs <<512 tokens; answers stay concise.
    max_output_tokens: int = 512

    @classmethod
    def from_env(cls) -> "OllamaConfig":
        return cls(
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
            model=os.getenv("OLLAMA_MODEL", "qwen2.5-coder:latest"),
            timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "300")),
            temperature=float(os.getenv("OLLAMA_TEMPERATURE", "0")),
            keep_alive=os.getenv("OLLAMA_KEEP_ALIVE", "24h"),
            max_output_tokens=int(os.getenv("OLLAMA_MAX_OUTPUT_TOKENS", "512")),
        )


def get_ollama_config() -> OllamaConfig:
    return OllamaConfig.from_env()
