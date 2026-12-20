"""Multi-turn conversation context (Phase 5).

Stores turns (user / assistant / tool execution summaries) and renders a
trimmed message history for the LLM. Tool turns are rendered as compact
text summaries so follow-ups like "and for sick leave?" have context,
without replaying full protocol transcripts.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Turn:
    role: str  # "user" | "assistant" | "tool"
    content: str
    tool_name: str | None = None
    tool_arguments: dict | None = None
    tool_success: bool | None = None


@dataclass
class ConversationManager:
    max_turns: int = 10  # user+assistant pairs kept
    turns: list[Turn] = field(default_factory=list)

    def add_user(self, content: str) -> None:
        self.turns.append(Turn(role="user", content=content))

    def add_assistant(self, content: str) -> None:
        self.turns.append(Turn(role="assistant", content=content))

    def add_tool_turn(
        self,
        tool_name: str,
        arguments: dict,
        success: bool,
        summary: str,
    ) -> None:
        self.turns.append(Turn(
            role="tool", content=summary, tool_name=tool_name,
            tool_arguments=dict(arguments), tool_success=success,
        ))

    def history_messages(self) -> list[dict]:
        """Recent turns as provider-agnostic chat messages (oldest first)."""
        # Trim to whole recent exchanges: keep the last max_turns user turns
        # plus everything after the first of them.
        user_indexes = [i for i, t in enumerate(self.turns) if t.role == "user"]
        start = 0
        if len(user_indexes) > self.max_turns:
            start = user_indexes[-self.max_turns]
        messages: list[dict] = []
        for turn in self.turns[start:]:
            if turn.role == "tool":
                # Tool turns are internal audit/context only and are NOT sent
                # to the LLM: the assistant's answer already summarizes the
                # result, and rendering raw tool logs as messages caused
                # models to echo them back as answers (live-smoke verified).
                continue
            messages.append({"role": turn.role, "content": turn.content})
        return messages

    def clear(self) -> None:
        self.turns.clear()

    def __len__(self) -> int:
        return len(self.turns)
