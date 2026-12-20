"""Example: ask the HR agent (needs Ollama running + a Qwen model pulled).

Shows a read question, then a write that waits for human approval and is
executed only after an explicit approve call.
Run (from the project root, DB seeded):
    python examples/agent_demo.py
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # project root

from agent.hr_agent import HRAgent
from config.settings import Settings
from database.models import Actor

BOB = Actor("EMP102", "employee")  # demo requester


def main() -> None:
    settings = replace(Settings.from_env(),
                       hr_actor_id=BOB.employee_id, hr_actor_role=BOB.role)
    agent = HRAgent.from_settings(settings)
    with agent:
        print("Q: How many casual leaves do I have?")
        resp = agent.ask("How many casual leaves do I have?")
        print(f"A: {resp.answer}  [tool={resp.tool_used} via {resp.selection_source}]")

        print("\nQ: Apply for casual leave from 2028-01-05 to 2028-01-07")
        pending = agent.ask("Apply for casual leave from 2028-01-05 to 2028-01-07")
        print(f"A: {pending.answer}")
        print(f"Status: {pending.status} (nothing executed yet)")

        print("\n[Human approves in the Approval Center / code:]")
        approved = agent.approve_approval(pending.approval_token)
        print(f"A: {approved.answer}")
        print(f"Executed: tool={approved.tool_used} success={approved.success}")


if __name__ == "__main__":
    main()
