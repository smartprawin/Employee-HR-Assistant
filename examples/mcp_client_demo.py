"""Example: talk to the HR MCP server directly — no LLM involved.

Discovers tools dynamically, then calls a read tool and a policy search.
Run (from the project root, DB seeded):
    python examples/mcp_client_demo.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # project root

from config.settings import Settings
from mcp_client.client import MCPClientConfig, SyncMCPClient


def main() -> None:
    settings = Settings.from_env()
    client = SyncMCPClient(config=MCPClientConfig.from_settings(settings))
    with client:
        registry = client.discover_tools()
        print(f"Discovered {len(registry)} tools:")
        for tool in registry.all():
            kind = "read-only" if tool.read_only else "WRITE"
            print(f"  [{kind}] {tool.name} - required: {tool.required_params or 'none'}")

        balance = client.call_tool(
            "get_leave_balance", {"employee_id": "EMP101", "leave_type": "Casual Leave"})
        print("\nget_leave_balance(EMP101, Casual Leave) ->")
        print(" ", balance.to_dict())

        policies = client.call_tool(
            "search_hr_policies", {"query": "maternity leave"})
        print("\nsearch_hr_policies('maternity leave') -> count:", policies.data["count"])
        for p in policies.data["results"]:
            print(f"  - {p['policy_id']}: {p['title']} (score {p['match_score']})")


if __name__ == "__main__":
    main()
