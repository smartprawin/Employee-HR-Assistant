"""Streamlit UI (Phase 7): chat, dashboard, approval center, monitoring.

Run:
    streamlit run app.py

Design notes:
- The HRAgent + SyncMCPClient pair lives in st.session_state and is
  (re)built when the sidebar actor changes. Agent actor and MCP-server
  actor are always switched together (both derive from one Settings), so
  agent-side identity pinning and server-side RBAC stay consistent.
- The MCP server subprocess connects lazily on first chat/dashboard use,
  not at page load.
- Monitoring traces are operational records only (query, tool, status,
  duration) — never chain-of-thought — with sensitive values redacted.
- "Login" here is a local demo actor picker (no real authentication);
  production auth would set the same session actor from verified identity.
"""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import datetime

import streamlit as st

from agent.hr_agent import HRAgent
from config.settings import Settings
from database.models import Actor
from mcp_client.client import MCPClientConfig, SyncMCPClient
from monitoring.execution_logger import ExecutionLogger
from monitoring.redaction import redact_mapping  # re-exported for tests/UI

SCREENS = ("💬 AI Chat", "📊 Dashboard", "✅ Approval Center", "🔍 Monitoring")


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested without Streamlit execution)
# ---------------------------------------------------------------------------

def actor_options_from_employees(employees: list[dict]) -> list[Actor]:
    """Build picker options (Actor{id, role}) from search_employees results."""
    options: list[Actor] = []
    for emp in employees or []:
        if emp.get("employee_id"):
            options.append(Actor(emp["employee_id"], emp.get("role") or "employee"))
    return options


def settings_for_actor(settings: Settings, actor: Actor) -> Settings:
    """Settings whose HR actor (agent + server env) is `actor`."""
    return replace(settings, hr_actor_id=actor.employee_id, hr_actor_role=actor.role)


def build_trace(actor_id: str, action: str, *, query=None, tool=None,
                success=True, status="completed", duration_ms=0,
                detail=None) -> dict:
    """One monitoring record (operational event only, no chain-of-thought)."""
    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "actor": actor_id,
        "action": action,
        "query": query,
        "tool": tool,
        "status": status,
        "success": success,
        "duration_ms": round(duration_ms),
        "detail": redact_mapping(detail) if detail is not None else None,
    }


def balances_to_rows(data: dict | None) -> list[dict]:
    """Normalize get_leave_balance(all types) data to dashboard rows."""
    if not data:
        return []
    balances = data.get("balances") or data.get("results") or []
    return [
        {
            "Leave type": b.get("leave_type"),
            "Total": b.get("total_leave"),
            "Used": b.get("used_leave"),
            "Available": b.get("available_leave"),
        }
        for b in balances
    ]


def history_to_rows(data: dict | None) -> list[dict]:
    if not data:
        return []
    return [
        {
            "ID": r.get("request_id"),
            "Type": r.get("leave_type"),
            "From": r.get("start_date"),
            "To": r.get("end_date"),
            "Days": r.get("days"),
            "Status": r.get("status"),
        }
        for r in (data.get("results") or [])
    ]


# ---------------------------------------------------------------------------
# Session-scoped agent management
# ---------------------------------------------------------------------------

def _close_agent() -> None:
    agent = st.session_state.get("agent")
    if agent is not None:
        try:
            agent.__exit__()
        except Exception:
            pass
    st.session_state.pop("agent", None)
    st.session_state.pop("agent_connected", None)


def _build_agent(settings: Settings, actor: Actor) -> HRAgent:
    actor_settings = settings_for_actor(settings, actor)
    mcp_client = SyncMCPClient(config=MCPClientConfig.from_settings(actor_settings))
    agent = HRAgent.from_settings(actor_settings, mcp_client=mcp_client)
    agent.execution_logger = ExecutionLogger()  # Phase 8: logs/executions.jsonl
    return agent


def ensure_agent(settings: Settings, actor: Actor, connect: bool = True) -> HRAgent:
    """Return the session agent for `actor`, (re)building on actor change.

    With connect=True the MCP subprocess is started on first use.
    """
    key = (actor.employee_id, actor.role)
    if st.session_state.get("agent_actor_key") != key:
        _close_agent()
        st.session_state["agent"] = _build_agent(settings, actor)
        st.session_state["agent_actor_key"] = key
        st.session_state["messages"] = []
        st.session_state["traces"] = []
    agent = st.session_state["agent"]
    if connect and not st.session_state.get("agent_connected"):
        agent.__enter__()
        st.session_state["agent_connected"] = True
    return agent


def _record_trace(trace: dict) -> None:
    st.session_state.setdefault("traces", []).append(trace)


def _file_log(trace: dict) -> None:
    """Persist a UI trace (dashboard/approval actions; chat is agent-logged)."""
    agent = st.session_state.get("agent")
    logger = getattr(agent, "execution_logger", None) if agent else None
    if logger is not None:
        logger.log(trace)


def _selected_actor(settings: Settings) -> Actor:
    options: list[Actor] = st.session_state.get("actor_options") or [settings.actor()]
    wanted = st.session_state.get("actor_select")
    for opt in options:
        if opt.employee_id == wanted:
            return opt
    return options[0]


def _load_actor_options(settings: Settings) -> None:
    """Discover employees via a short-lived HR-admin-actor MCP call."""
    try:
        bootstrap = _build_agent(settings, settings.actor())
        with bootstrap:
            result = bootstrap.tool_caller.call_tool("search_employees", {"query": ""})
        options = actor_options_from_employees((result.data or {}).get("results") or [])
        if options:
            st.session_state["actor_options"] = options
            st.sidebar.success(f"Loaded {len(options)} employees.")
    except Exception as exc:  # graceful: keep the default actor option
        st.sidebar.warning(f"Could not load employee list ({type(exc).__name__}).")


# ---------------------------------------------------------------------------
# Screens
# ---------------------------------------------------------------------------

def _render_chat(settings: Settings, actor: Actor) -> None:
    st.header("💬 AI Chat")
    st.caption("Ask about leave balances, employees, or HR policies. "
               "Write actions will wait for your approval first.")
    for msg in st.session_state.get("messages", []):
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    query = st.chat_input("e.g. How many casual leaves do I have?")
    if query:
        st.session_state.setdefault("messages", []).append(
            {"role": "user", "content": query})
        with st.chat_message("user"):
            st.markdown(query)
        agent = ensure_agent(settings, actor, connect=True)
        start = time.monotonic()
        with st.spinner("Thinking (local model — may take a moment)..."):
            resp = agent.ask(query)
        duration = (time.monotonic() - start) * 1000
        _record_trace(build_trace(
            actor.employee_id, "chat", query=query, tool=resp.tool_used,
            success=resp.success, status=resp.status, duration_ms=duration,
            detail={"selection_source": resp.selection_source,
                    "tool_result": resp.tool_result.to_dict() if resp.tool_result else None},
        ))
        st.session_state["messages"].append({"role": "assistant", "content": resp.answer})
        with st.chat_message("assistant"):
            st.markdown(resp.answer)
        if resp.status == "pending_approval":
            st.info("This write needs your approval — open the "
                    "**✅ Approval Center** to review and approve/reject it.")
        elif resp.tool_used:
            st.caption(f"Tool: {resp.tool_used} · via {resp.selection_source} · "
                       f"{duration:.0f} ms")


def _render_dashboard(settings: Settings, actor: Actor) -> None:
    st.header("📊 Dashboard")
    if st.button("🔄 Load / refresh my HR data"):
        agent = ensure_agent(settings, actor, connect=True)
        caller = agent.tool_caller
        start = time.monotonic()
        profile = caller.call_tool("get_employee_details", {"employee_id": actor.employee_id})
        balances = caller.call_tool("get_leave_balance", {"employee_id": actor.employee_id})
        history = caller.call_tool("get_leave_history", {"employee_id": actor.employee_id})
        trace = build_trace(
            actor.employee_id, "dashboard_load", tool="get_employee_details+get_leave_balance+get_leave_history",
            success=profile.success and balances.success and history.success,
            duration_ms=(time.monotonic() - start) * 1000)
        _record_trace(trace)
        _file_log(trace)
        st.session_state["dashboard"] = {
            "profile": profile.data, "balances": balances.data, "history": history.data,
        }

    dash = st.session_state.get("dashboard")
    if not dash:
        st.info("Press the button above to load your profile, leave balances, and history.")
        return
    profile = dash.get("profile") or {}
    if profile.get("success") is False:
        st.error(f"Could not load profile: {profile.get('error')}")
        return
    st.subheader(f"{profile.get('name', actor.employee_id)} — {profile.get('job_title') or ''}")
    st.caption(f"{actor.employee_id} · {profile.get('department_name') or ''} · "
               f"role: {actor.role} · manager: {profile.get('manager_id') or '—'}")

    rows = balances_to_rows(dash.get("balances"))
    if rows:
        st.subheader("Leave balances")
        cols = st.columns(len(rows))
        for col, row in zip(cols, rows):
            col.metric(row["Leave type"], f"{row['Available']} days",
                       delta=f"of {row['Total']} · used {row['Used']}")
    else:
        st.info("No leave balance data returned.")

    st.subheader("Leave request history")
    hist = history_to_rows(dash.get("history"))
    if hist:
        st.dataframe(hist, use_container_width=True, hide_index=True)
    else:
        st.info("No leave requests found.")


def _render_approvals(settings: Settings, actor: Actor) -> None:
    st.header("✅ Approval Center")
    st.caption("Write operations wait here until you approve or reject them. "
               "Nothing executes without your explicit approval.")
    agent = ensure_agent(settings, actor, connect=False)
    pending = agent.pending_approvals()
    if not pending:
        st.success("No pending approvals. Ask the chat to submit/cancel leave to create one.")
        return
    if st.session_state.pop("approval_feedback", None):
        st.toast(st.session_state.get("approval_feedback_msg", "Done"))

    for preview in pending:
        with st.container(border=True):
            st.markdown(f"**{preview['summary']}**")
            st.write(
                f"Requested by: {preview['requested_by']} ({preview['requested_by_role']}) · "
                f"Expires in {preview['expires_in_seconds']:.0f}s")
            st.json(redact_mapping(preview["arguments"]))
            col_ok, col_no = st.columns(2)
            token = preview["token"]
            if col_ok.button("✅ Approve", key=f"approve_{token}", use_container_width=True):
                start = time.monotonic()
                resp = agent.approve_approval(token)
                _record_trace(build_trace(
                    actor.employee_id, "approve", tool=preview["tool_name"],
                    success=resp.success, status=resp.status,
                    duration_ms=(time.monotonic() - start) * 1000,
                    detail={"arguments": preview["arguments"]}))
                # agent.approve_approval also file-logs; UI trace stays in-memory
                st.session_state["messages"].append(
                    {"role": "assistant", "content": resp.answer})
                st.session_state["approval_feedback"] = True
                st.session_state["approval_feedback_msg"] = resp.answer
                st.rerun()
            if col_no.button("❌ Reject", key=f"reject_{token}", use_container_width=True):
                start = time.monotonic()
                resp = agent.reject_approval(token)
                _record_trace(build_trace(
                    actor.employee_id, "reject", tool=preview["tool_name"],
                    success=False, status=resp.status,
                    duration_ms=(time.monotonic() - start) * 1000,
                    detail={"arguments": preview["arguments"]}))
                st.session_state["messages"].append(
                    {"role": "assistant", "content": resp.answer})
                st.session_state["approval_feedback"] = True
                st.session_state["approval_feedback_msg"] = resp.answer
                st.rerun()


def _render_monitoring(settings: Settings, actor: Actor) -> None:
    st.header("🔍 Agent Monitoring")
    st.caption("Operational traces for this session (sensitive values redacted; "
               "no reasoning exposed).")
    traces = st.session_state.get("traces") or []
    if not traces:
        st.info("No activity yet this session. Chat, load the dashboard, or act on "
                "approvals to generate traces — persisted entries are below.")
    else:
        st.dataframe(
            [{k: v for k, v in t.items() if k != "detail"} for t in traces],
            use_container_width=True, hide_index=True,
        )
        with st.expander("Trace details (redacted)"):
            st.json(redact_mapping(traces))

    # Persistent Phase 8 execution log (all actors/processes sharing the file)
    logger = ExecutionLogger()
    persisted = logger.recent(100)
    with st.expander(f"Persistent execution log ({logger.path.name}, {len(persisted)} recent)"):
        if persisted:
            st.dataframe(persisted, use_container_width=True, hide_index=True)
        else:
            st.info("No persisted log entries yet.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    st.set_page_config(page_title="AI HR Assistant", page_icon="🧑‍💼", layout="wide")
    settings = Settings.from_env()

    with st.sidebar:
        st.title("🧑‍💼 AI HR Assistant")
        options: list[Actor] = st.session_state.get("actor_options") or [settings.actor()]
        st.selectbox(
            "Acting as (session identity)",
            options=[o.employee_id for o in options],
            index=0, key="actor_select",
            help="Demo login: identity is pinned for the agent and the MCP server (RBAC).",
        )
        if st.button("Load employee list"):
            _load_actor_options(settings)
        screen = st.radio("Screen", SCREENS)
        st.divider()
        st.caption("Local demo — no real authentication. Ollama + MCP server "
                   "start lazily on first use.")

    actor = _selected_actor(settings)

    # Actor switched since last run? ensure_agent() rebuilds (and clears
    # conversation/traces/pending approvals tied to the previous actor).
    if st.session_state.get("agent_actor_key") not in (None, (actor.employee_id, actor.role)):
        st.session_state.pop("dashboard", None)

    if screen == SCREENS[0]:
        _render_chat(settings, actor)
    elif screen == SCREENS[1]:
        _render_dashboard(settings, actor)
    elif screen == SCREENS[2]:
        _render_approvals(settings, actor)
    else:
        _render_monitoring(settings, actor)


if __name__ == "__main__":
    main()
