"""Agent package (Phase 5): Ollama client, tool selection, conversation, orchestration."""

from agent.conversation_manager import ConversationManager
from agent.hr_agent import AgentResponse, HRAgent
from agent.llm_client import LLMConnectionError, LLMError, OllamaClient
from agent.tool_selector import ToolSelector

__all__ = [
    "AgentResponse",
    "ConversationManager",
    "HRAgent",
    "LLMConnectionError",
    "LLMError",
    "OllamaClient",
    "ToolSelector",
]
