"""MCP server bootstrap (Phase 3).

Exposes the 10 HR tools (employee / leave / policy) over MCP (stdio by
default) using the official Python MCP SDK (FastMCP). Tools are thin
wrappers over the Phase 2 services; this server holds no business logic.

Authenticated actor: tools that need an Actor use the server-configured
actor (env HR_ACTOR_ID / HR_ACTOR_ROLE, defaulting to the seeded HR admin
for local standalone use). The actor is never taken from tool arguments /
the LLM. Phase 7 will supply the real session actor; tests inject actors
via create_server(actor=...).

Run:
    python -m mcp_server.server            # stdio transport
"""

from __future__ import annotations

import sqlite3

from mcp.server.fastmcp import FastMCP

from config.settings import Settings, get_settings
from database.connection import init_db
from database.models import Actor
from mcp_server.employee_tools import register_employee_tools
from mcp_server.leave_tools import register_leave_tools
from mcp_server.policy_tools import register_policy_tools
from services.employee_service import EmployeeService
from services.leave_service import LeaveService
from services.policy_service import PolicyService

SERVER_NAME = "employee-hr-assistant"


def create_server(
    conn: sqlite3.Connection | None = None,
    settings: Settings | None = None,
    actor: Actor | None = None,
) -> FastMCP:
    """Build the HR MCP server.

    Args:
        conn: Open SQLite connection (tests pass an isolated seeded DB).
            If omitted, one is opened from settings.database_path (tables
            created if missing; caller keeps ownership of any passed conn).
        settings: Configuration; defaults to environment settings.
        actor: Authenticated Actor for RBAC/requester identity. Defaults to
            settings.actor() (HR_ACTOR_ID / HR_ACTOR_ROLE env).
    """
    settings = settings or get_settings()
    if conn is None:
        conn = init_db(settings.database_path)
    resolved_actor = actor if actor is not None else settings.actor()

    mcp = FastMCP(SERVER_NAME)
    register_employee_tools(mcp, EmployeeService(conn), resolved_actor)
    register_leave_tools(mcp, LeaveService(conn), resolved_actor)
    register_policy_tools(mcp, PolicyService(conn, settings.policies_dir))
    return mcp


# Alias: intuitive name for "build the app server".
build_server = create_server


def main() -> None:
    """Run the MCP server over stdio (the Phase 4 client connects to this)."""
    create_server().run()


if __name__ == "__main__":
    main()
