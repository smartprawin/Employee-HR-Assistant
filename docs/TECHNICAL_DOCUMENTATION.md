# Technical Documentation — AI-Powered Employee HR Assistant Using MCP

> **Purpose:** Complete technical reference for developers and users of this
> project — architecture, technology stack, MCP tool contracts, database design,
> agent workflow, human-in-the-loop approval, Streamlit screens, roadmap, testing
> scenarios, and the master project prompt.
>
> **How to use this file:** [`README.md`](../readme.md) is the short user-facing
> overview (what it is + how to get started). This document is the single,
> separate reference to consult for *how it works, why it is designed that way,
> and what is planned next*. Keep both updated together.
> Runnable demos with real output: [`EXAMPLES.md`](EXAMPLES.md) + [`../examples/`](../examples/).
>
> **Current status (2026-12-20):** Phases 1–9 are complete — environment,
> SQLite schema + fictional seed data (`data/hr.db`), employee/leave/policy
> services with RBAC, sample policy documents, the MCP server exposing all
> 10 HR tools, the MCP client with dynamic discovery/execution, the agent
> (Ollama/Qwen) with validated dynamic tool selection + multi-turn
> conversation, human-in-the-loop approval for write operations, the
> Streamlit UI (chat, dashboard, approval center, monitoring), the
> testing/validation suite with persistent structured logging, and
> documentation/finalization (runnable `examples/` + `docs/EXAMPLES.md`
> with real captured output).
> 160 passing tests (46 service/db + 32 MCP tool/server + 16 MCP client +
> 25 agent + 13 approvals + 8 UI + 7 monitoring + 11 end-to-end), plus
> live smoke tests against real Ollama and a headless Streamlit launch
> check. All roadmap phases are done; remaining items are future
> enhancements only (real authentication, persisted approvals, GPU
> inference tuning) — see Section 17.

---

## Table of contents

1. [Project overview](#1-project-overview)
2. [Technology stack](#2-technology-stack)
3. [System architecture](#3-system-architecture)
4. [Project structure](#4-project-structure)
5. [Configuration](#5-configuration)
6. [Setup and prerequisites](#6-setup-and-prerequisites)
7. [Functional modules](#7-functional-modules)
8. [MCP tools](#8-mcp-tools)
9. [Agentic AI workflow](#9-agentic-ai-workflow)
10. [Human-in-the-loop approval](#10-human-in-the-loop-approval)
11. [Database design and access control](#11-database-design-and-access-control)
12. [Streamlit screens](#12-streamlit-screens)
13. [Monitoring, logging, and error handling](#13-monitoring-logging-and-error-handling)
14. [Security principles](#14-security-principles)
15. [Development roadmap](#15-development-roadmap)
16. [Testing scenarios](#16-testing-scenarios)
17. [Current status and first milestone](#17-current-status-and-first-milestone)
18. [Troubleshooting / FAQ](#18-troubleshooting--faq)
19. [Glossary](#19-glossary)
- [Appendix A — Master prompt for an AI coding agent](#appendix-a--master-prompt-for-an-ai-coding-agent)
- [Appendix B — Example conversations](#appendix-b--example-conversations)

---

## 1. Project overview

### 1.1 What we are building

An AI-powered HR assistant that lets employees interact with HR systems in
natural language instead of navigating multiple HR portals — e.g.:

- *"How many leave days do I have remaining?"*
- *"Apply for leave from January 5 to January 7."*
- *"Show me the maternity leave policy."*
- *"Who is the manager of employee EMP102?"*
- *"What is the work-from-home policy?"*
- *"Show my previous leave requests."*

The assistant understands the question, identifies the appropriate MCP tool,
executes it, retrieves information from the database or policy documents, and
generates a meaningful response.

### 1.2 Core architectural principle

> The LLM decides **which** tool is relevant; the actual operation is executed
> by Python tools through the **Model Context Protocol (MCP)**. The LLM never
> directly modifies database records, and sensitive write operations require
> explicit human approval before execution.

MCP is the communication protocol between the AI application and external
tools. It is not itself the AI agent or the reasoning engine.

This document is written so that a developer or AI coding assistant (Cursor,
Claude Code, Windsurf, GitHub Copilot, etc.) can understand: (1) what we are
building, (2) why, (3) how the architecture should work, (4) which technologies
to use, (5) how MCP client–server communication works, (6) how the AI discovers
and executes tools dynamically, (7) how human approval works, and (8) how to
implement and test everything step by step.

---

## 2. Technology stack

| Component | Technology | Notes |
|---|---|---|
| Programming language | Python 3.13 (3.10+ supported) | Verified on Python 3.13.7 |
| AI model | Qwen 2.5 (local) | Exact tag must be tested for tool-calling support in Phase 5 |
| Local inference | Ollama | `http://localhost:11434` by default |
| Agent framework | Python-based custom agent | No external agent framework |
| Tool integration | MCP (official Python SDK) | Client–server architecture |
| Frontend | Streamlit | Chat, dashboard, approval center, monitoring |
| Database | SQLite (initially) | Local file, gitignored |
| Testing | pytest | Unit, integration, end-to-end |

Exact verified dependency versions are pinned in
[`requirements.txt`](../requirements.txt):

```text
mcp==1.30.0
streamlit==1.68.0
httpx==0.29.0
pytest==9.2.0
```

---

## 3. System architecture

```mermaid
flowchart TD
    EMP[Employee] --> UI[Streamlit UI]
    UI --> AGENT[Python Agent]
    AGENT --> OLLAMA[Ollama Client]
    OLLAMA --> LLM[Qwen 2.5 LLM]
    LLM --> INTENT[Intent Analysis / Tool Selection]
    INTENT -->|read operations| MCP_C[MCP Client<br/>Tool Discovery]
    INTENT -->|write operations:<br/>approval checkpoint| APPROVE[Human-in-the-Loop<br/>Approval]
    APPROVE --> MCP_C
    MCP_C --> MCP_S[MCP Server]
    MCP_S --> EMP_T[Employee Tools]
    MCP_S --> LEAVE_T[Leave Tools]
    MCP_S --> POL_T[HR Policy Tools]
    EMP_T --> DATA[(Data Sources)]
    LEAVE_T --> DATA
    POL_T --> DATA
    DATA --> SQLITE[(SQLite)]
    DATA --> POLICIES[Policy Files]
    MCP_S -->|structured result| MCP_C
    MCP_C --> AGENT
    AGENT --> LLM
    LLM -->|natural-language answer| UI
```

**Request flow (read operation):**

1. Employee → Streamlit UI → Python agent → Ollama → Qwen 2.5 (intent analysis,
   tool selection).
2. Agent → MCP client (tool discovery) → MCP server → employee / leave / policy
   tools → SQLite or policy files.
3. Structured result returns MCP server → MCP client → Python agent →
   Qwen 2.5 → natural-language response → Streamlit UI.

**Write operations** (e.g. leave submission/cancellation) insert an approval
checkpoint between tool selection and execution — see
[Section 10](#10-human-in-the-loop-approval).

**Design intent:** presentation (Streamlit), orchestration (agent), tool
execution (MCP), business logic (services), and data access (database layer)
stay separate, so an MCP problem, an LLM problem, and a business-logic problem
can be distinguished and debugged independently.

---

## 4. Project structure

Actual layout in this repository today (Phase 1). Files marked *(planned)*
will be created in the phase shown in [Section 15](#15-development-roadmap).

```text
app.py                  # ✅ Phase 7 — Streamlit UI: chat/dashboard/approvals/monitoring
config/
├── settings.py         # env-based settings: DATABASE_PATH, POLICIES_DIR (Phase 2) ✅
└── model_config.py     # ✅ Phase 5 — Ollama config from env (model tag tested, see §9)
agent/                  # ✅ Phase 5
├── hr_agent.py         # orchestration: select → pin identity → execute → answer
├── llm_client.py       # Ollama /api/chat client (native tools + JSON mode)
├── prompt_templates.py # system prompt, adapter prompt, tool-result message
├── tool_selector.py    # validated cascade: native → content-JSON → structured adapter
└── conversation_manager.py  # multi-turn history (tool turns internal only)
mcp_client/             # ✅ Phase 4 — stdio client, dynamic discovery/execution
├── client.py           # HRMCPClient (async) + SyncMCPClient (background-loop facade)
├── tool_discovery.py   # DiscoveredTool/ToolRegistry built from server list_tools
├── tool_executor.py    # schema validation, invocation, ToolResult normalization, timeouts
└── errors.py           # MCPConnectionError / UnknownToolError / ToolValidationError
mcp_server/             # ✅ Phase 3 — FastMCP server, 10 tools over stdio
├── server.py           # create_server()/main(): bootstrap + tool registration
├── employee_tools.py   # get_employee_details, search_employees, get_manager_details
├── leave_tools.py      # balance/history/status/submit/cancel
├── policy_tools.py     # search_hr_policies, get_policy_details
├── common.py           # success/error envelopes, actor resolution, validation
└── approval_tools.py   # (intentionally not created — see Section 10 notes)
services/               # ✅ Phase 2 — RBAC enforced via Actor (session identity)
├── employee_service.py # get/search/manager details
├── leave_service.py    # balance/history/submit(PENDING)/cancel/decide
├── policy_service.py   # keyword search + details over policies/
└── errors.py           # NotFound / PermissionDenied / Validation errors
database/               # ✅ Phase 2
├── connection.py       # SQLite connections (FK on), init_db
├── models.py           # dataclasses: Employee, LeaveBalance, LeaveRequest, Actor...
├── schema.sql          # 7 tables (Section 11)
└── seed_data.py        # fictional data; python -m database.seed_data [--force]
policies/               # HR policy documents (markdown) ✅ Phase 2
├── leave_policy.md
├── work_from_home_policy.md
└── employee_handbook.md
approvals/              # ✅ Phase 6
└── approval_manager.py # payload-bound, owner-only, single-use, expiring approvals
monitoring/             # ✅ Phase 8
├── execution_logger.py # persistent JSONL logger (logs/executions.jsonl, gitignored)
├── trace_manager.py    # in-memory bounded trace ring + stats/context manager
└── redaction.py        # shared sensitive-value redaction (logger/UI/agents)
tests/                  # ✅ Phase 2–8: service/db + MCP + agent + approval + UI + monitoring/e2e tests (160 passing)
├── test_database.py        # schema, seed idempotency, FK enforcement
├── test_employee_service.py
├── test_leave_service.py
├── test_policy_service.py
├── test_employee_tools.py  # Phase 3: employee tools via in-process MCP server
├── test_leave_tools.py     # Phase 3: leave tools incl. submit/cancel + RBAC
├── test_policy_tools.py    # Phase 3: policy search/details, no fabrication
├── test_mcp_server.py      # Phase 3: registry (exactly 10 tools), annotations, actor config
├── test_mcp_client.py      # Phase 4: discovery/execution/errors/lifecycle + real stdio integration
├── test_approvals.py       # Phase 6: ownership, payload binding/tamper, single-use, expiry, reject-terminal
├── test_ui.py              # Phase 7: helpers/redaction + AppTest smoke (chat/approvals/monitoring/dashboard)
├── test_monitoring.py      # Phase 8: execution logger JSONL/redaction-on-disk, trace manager
└── test_end_to_end.py      # Phase 8: real-stack e2e (approval DB writes, cross-actor theft denial, RBAC, edge cases)
examples/               # ✅ Phase 9 — runnable demos
├── mcp_client_demo.py  # direct MCP client, no LLM
└── agent_demo.py       # agent Q&A + approval-gated write (needs Ollama)
logs/                   # execution logs (gitignored, created at runtime)
data/                   # local SQLite database (gitignored)
docs/
├── TECHNICAL_DOCUMENTATION.md   # this file
└── EXAMPLES.md                  # real run transcripts (Phase 9)
requirements.txt
.env.example            # copy to .env; never commit .env
.gitignore
readme.md
```

> Keep the application modular — do not put everything into one Python file.

---

## 5. Configuration

All configuration is via environment variables. Copy
[`.env.example`](../.env.example) to `.env` and adjust; `.env` is gitignored
and must never be committed.

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint |
| `OLLAMA_MODEL` | `qwen2.5-coder:latest` | Model tag used by the agent (alternative: `qwen2.5:7b`) |
| `DATABASE_PATH` | `data/hr.db` | SQLite database file |
| `POLICIES_DIR` | `policies` | HR policy documents directory |

Secrets and credentials must live outside source code (`.env` locally,
Streamlit secrets in deployment — `.streamlit/secrets.toml` is gitignored).

---

## 6. Setup and prerequisites

**Prerequisites:** Python 3.10+, [Ollama](https://ollama.com) installed.

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
Copy-Item .env.example .env

# 4. Verify the environment
.\.venv\Scripts\python.exe -c "import streamlit, mcp, httpx, pytest, sqlite3; print('Environment OK')"
```

**LLM model:** a Qwen 2.5 model must be available in Ollama before Phase 5:

```powershell
ollama pull qwen2.5-coder:latest   # or qwen2.5:7b
ollama list
```

> Note: if Ollama isn't running, the first `ollama` command auto-starts the
> server (and checks for updates), which takes a few seconds. The exact model
> tag's tool-calling support is tested in Phase 5 — do not assume every
> Qwen 2.5 variant supports native structured tool calls identically; if not,
> implement a validated structured-output adapter (see
> [Section 9](#9-agentic-ai-workflow)).

---

## 7. Functional modules

The application is divided into six independent modules:

| # | Module | Responsibilities |
|---|---|---|
| 1 | AI conversational assistant | Accept natural-language questions; maintain conversational context; identify intent; decide whether an MCP tool is required; generate human-readable responses |
| 2 | Employee information management | Retrieve employee profiles; search by employee ID; retrieve department/manager/job details, subject to authorization |
| 3 | Leave management | Check leave balance; submit leave requests; view leave history; check request status; cancel pending requests; require approval before submitting/cancelling |
| 4 | HR policy retrieval | Retrieve and search policy documents in natural language; answer from policy documents with references/source sections; never fabricate unsupported policy information |
| 5 | MCP tool orchestration | Connect MCP client↔server; discover tools dynamically (names, descriptions, input schemas); select the appropriate tool; execute calls; handle errors |
| 6 | Monitoring and approvals | Display execution history; track tool discovery/execution; show tool inputs/outputs with sensitive values redacted; human approval workflows; monitor errors and execution time |

---

## 8. MCP tools

*(Implemented — Phase 3: MCP server in `mcp_server/` (FastMCP, stdio);
Phase 4: dynamic discovery + execution in `mcp_client/`.)*

Individual business operations are exposed as MCP tools through the official
Python MCP SDK. Each tool must have: a unique name, a clear description, an
input JSON schema, input validation, business logic, a structured response,
error handling, and authorization checks.

**Phase 3 implementation notes:** tools are thin wrappers over the Phase 2
services and always return a structured envelope — success:
`{"success": True, ...}` (list results under `results`/`balances` with a
`count`), failure: `{"success": False, "error": ..., "error_type": ...}`
mapped from `services/errors.py`. Read tools carry `readOnlyHint=True`;
`submit_leave_request`/`cancel_leave_request` are flagged as writes
(cancel also `destructiveHint=True`). The RBAC/requester `Actor` comes from
server configuration (`HR_ACTOR_ID`/`HR_ACTOR_ROLE` env, default seeded HR
admin `EMP104`) or `create_server(actor=...)` in tests — never from tool
arguments; `submit_leave_request` therefore takes no `employee_id`.
Run standalone with `python -m mcp_server.server` (stdio).

**Phase 4 client notes (`mcp_client/`):** `HRMCPClient` spawns the server
over stdio (`MCPClientConfig.from_settings()` propagates database/policies/
actor env), initializes a session, and discovers tools dynamically into a
`ToolRegistry` (name/description/input schema/`readOnlyHint`; nothing is
hardcoded — verified with arbitrary fake tool names). `ToolExecutor`
validates calls client-side against the discovered schema (unknown tool /
missing required argument ⇒ graceful `ToolResult`, server never called),
applies a per-call timeout (default 30s), and normalizes results:
`structuredContent` envelope first, then JSON text, then plain text;
envelope `success=False` and transport failures both become
`ToolResult(success=False, ...)` instead of raising. `SyncMCPClient` wraps
the async client on a background event-loop thread for the sync Streamlit
UI. Smoke-test with `python -m mcp_client.client`.

| Tool name | Purpose | Operation |
|---|---|---|
| `get_employee_details` | Retrieve employee profile | Read |
| `search_employees` | Search employees | Read |
| `get_manager_details` | Retrieve manager information | Read |
| `get_leave_balance` | Check available leave | Read |
| `get_leave_history` | Retrieve leave history | Read |
| `submit_leave_request` | Submit leave application | **Write — approval required** |
| `cancel_leave_request` | Cancel a leave request | **Write — approval required** |
| `get_leave_request_status` | Check request status | Read |
| `search_hr_policies` | Search policy documents | Read |
| `get_policy_details` | Retrieve policy information | Read |

### Example tool contract

```text
get_leave_balance(employee_id: str, leave_type: str)
```

Expected structured response:

```json
{
  "success": true,
  "employee_id": "EMP101",
  "leave_type": "Casual Leave",
  "total_leave": 12,
  "used_leave": 4,
  "available_leave": 8
}
```

The MCP client must connect to the server, discover tools dynamically,
retrieve their descriptions/schemas, make the definitions available to the
agent, invoke the selected tool, process structured responses, and handle
connection/execution failures. **Do not hardcode** a mapping of every user
question to a specific tool.

---

## 9. Agentic AI workflow

*(Implemented — Phase 5: `agent/`.)* The agent dynamically selects tools
instead of hardcoding conditions for every question.

**Phase 5 implementation notes (model tag tested first, as required):**
live probes against Ollama 0.31.1 showed the configured default
`qwen2.5-coder:latest` does **not** return structured `tool_calls` — it
emits the call as JSON text in message content — while `llama3.2:latest`
returns proper structured `tool_calls`. `ToolSelector` therefore uses a
validated cascade: (1) native `tool_calls`, (2) content-JSON parsing,
(3) structured-output (`format=json`) adapter — every candidate checked
against the dynamically discovered registry (unknown/hallucinated tool
names are rejected, never executed; arguments are sanitized to the
discovered schema). Prose answers from the model are verified by the
adapter before acceptance, because the coder tag was observed inventing
HR numbers in prose on follow-ups. Identity: the agent pins the
`employee_id` argument to the session actor for `employee` users
(managers/HR may query others; server RBAC decides) — LLM-supplied IDs are
never trusted. Write tools are blocked by default (`allow_writes=False`)
pending the Phase 6 approval gate. Live smoke (real Ollama + real MCP
server): "casual leaves?" → `get_leave_balance` → "8 available"; follow-up
"sick leaves?" → tool via adapter → "8 available"; policy question →
`search_hr_policies` with source citation.

**Worked example — *"How many casual leaves do I have?"***

1. **Receive query** — Streamlit captures the employee's question.
2. **LLM reasoning** — Qwen 2.5 identifies intent: leave-balance retrieval.
3. **Discover tools** — MCP client retrieves available tool definitions.
4. **Select tool** — LLM selects `get_leave_balance`.
5. **Prepare arguments** — agent supplies the authenticated employee ID
   (from session, never from the LLM) and leave type "Casual Leave".
6. **Execute** — MCP client invokes the server tool; tool queries SQLite.
7. **Respond** — Qwen 2.5 converts the structured result to natural language.

Example final response:

> You currently have **8 Casual Leave days** available.
> Total allocation: 12 days · Used: 4 days · Remaining: 8 days
> *(Retrieved from the employee leave management system.)*

**Technical requirement:** use Qwen 2.5's tool-calling capability **or** a
controlled tool-selection adapter. Test the exact Ollama model tag first; if
native tool calling is unavailable, implement a validated structured-output
adapter. Support multi-turn conversations, and handle tool-execution errors
explicitly — never silently ignore failures or report success when an
operation failed.

---

## 10. Human-in-the-loop approval

*(Implemented — Phase 6: `approvals/ApprovalManager` + agent integration;
the Streamlit buttons that call it arrive in Phase 7.)* Sensitive write
operations must not execute automatically.

**Phase 6 implementation notes:** when the agent selects a write tool it
creates a pending approval and returns `status="pending_approval"` with a
preview (tool, arguments, requester, summary, expiry) — nothing executes.
`HRAgent.approve_approval(token)` (called by the human-facing layer, never
by the LLM) validates ownership (same authenticated actor), payload hash
(SHA-256 over tool+arguments+requester; mutation voids the token), expiry
(default TTL 300s), and state, then consumes the token for **exactly one**
execution (`PENDING → APPROVED → EXECUTED`). `reject_approval` is terminal
and guarantees no execution. Approval state is process-local in-memory
(persisting it is a Phase 8 option; the API would not change). Deliberate
deviation from the earlier layout sketch: **no approval MCP tools are
exposed to the LLM** (`mcp_server/approval_tools.py` not created) — an
LLM-callable approve tool would let the model approve its own actions,
violating the guarantee below. `allow_writes=True` remains as an explicit
dev/test auto-approve shortcut. Live-verified: ask → pending (DB
unchanged) → approve → exactly one PENDING leave row → second approve
rejected with no duplicate.

**Example — *"Apply for casual leave for January 5 to January 7"*:**

1. Agent identifies leave-application intent.
2. Agent retrieves employee identity from the **authenticated session**.
3. Agent validates dates, leave type, leave balance, and applicable rules.
4. Agent prepares a request and displays a preview:

   | Field | Value |
   |---|---|
   | Employee ID | EMP101 |
   | Leave type | Casual Leave |
   | From / To | January 5 → January 7 |
   | Duration | 3 days |

5. Employee explicitly approves (real Streamlit interaction — `Approve` /
   `Reject` buttons, not a decorative screen).
6. Only after approval does the agent execute the MCP write tool.
7. Agent returns the leave-request ID and submission status.

**Backend guarantees:** the approval must belong to the authenticated
employee, match the exact request payload, and be single-use (approval
tokens or equivalent server-side state). The LLM must never approve its own
actions. Rejecting an approval means **no** leave submission occurs.

---

## 11. Database design and access control

*(Implemented — Phase 2: `database/schema.sql`, `database/connection.py`,
`database/models.py`, `database/seed_data.py`.)* SQLite initially, to avoid
infrastructure complexity. Use fictional employee records for development.

| Table | Important fields |
|---|---|
| `employees` | `employee_id`, `name`, `email`, `department_id`, `manager_id` |
| `departments` | `department_id`, `department_name` |
| `leave_balances` | `employee_id`, `leave_type`, `total_days`, `used_days` |
| `leave_requests` | `request_id`, `employee_id`, `leave_type`, `start_date`, `end_date`, `status` |
| `hr_policies` | `policy_id`, `title`, `category`, `document_path` |
| `approvals` | `approval_id`, `request_id`, `approver_id`, `status`, `approved_at` |
| `audit_logs` | `log_id`, `employee_id`, `action`, `timestamp`, `status` |

Database operations go through separate service/repository layers. Do not
hardcode employee information in business logic.

### Role-based access control

| Role | Access |
|---|---|
| Employee | Own information; submit own requests |
| Manager | Permitted team information; approve requests |
| HR administrator | Authorized HR records; manage policies |

> Do not rely on an employee ID supplied by the LLM as proof of identity.
> Derive identity from the authenticated session and enforce authorization at
> the server/service layer. Employees must not access other employees'
> private information without authorization.

---

## 12. Streamlit screens

*(Implemented — Phase 7: `app.py`.)* Four main screens:

1. **AI Chat** — Employee conversations and HR queries.
2. **Employee Dashboard** — Profile, leave balances, request history. (The
   master prompt in Appendix A also lists a *Leave Management* screen.)
3. **Approval Center** — Pending requests and approval actions (real
   Approve/Reject interactions).
4. **Agent Monitoring** — MCP tools, execution traces, error logs (see
   [Section 13](#13-monitoring-logging-and-error-handling)).

**Phase 7 implementation notes:** the `HRAgent` + `SyncMCPClient` pair is
held in `st.session_state` and connects lazily (MCP subprocess starts on
first chat/dashboard use, not at page load). The sidebar actor picker is a
local-demo login: switching actor rebuilds agent **and** server env from
one `Settings` (via `dataclasses.replace`), keeping agent identity pinning
and server RBAC consistent, and clears per-actor conversation/traces/
pending approvals. Employee list loading discovers actors dynamically via
`search_employees` rather than hardcoding records. Approval Center buttons
call the real Phase 6 `approve_approval`/`reject_approval`; results are
also appended to chat history. Monitoring records operational traces
(query, tool, status, duration, redacted detail — tokens/emails masked) at
the UI layer; the persistent execution logger remains Phase 8. Run with
`streamlit run app.py`.

---

## 13. Monitoring, logging, and error handling

*(Implemented — Phase 7 UI traces + Phase 8 persistent logger:
`monitoring/`.)* The monitoring screen tracks, per interaction:

- User query and detected intent
- Selected MCP tool and its input arguments (**sensitive values redacted**)
- Tool execution status and response summary
- LLM response, approval status, and total execution duration

Do **not** expose chain-of-thought reasoning — log operational events and
concise decision summaries instead.

Handle explicitly (with structured logs): Ollama connection failures, MCP
server connection failures, tool-discovery failures, invalid tool arguments,
database errors, authorization failures, model timeouts, and unexpected LLM
responses.

**Phase 8 implementation notes:** `ExecutionLogger` appends redacted JSONL
records (timestamp, actor, action, query, tool, status, success, duration,
detail) to `logs/executions.jsonl` (path overridable via
`EXECUTION_LOG_PATH`); logging is best-effort (returns `False`, never
raises) and tolerates torn final lines on read. `TraceManager` keeps a
bounded in-memory ring with filter/stats for live views. The agent logs
chat/approve/reject when a logger is attached (the UI attaches one per
session; dashboard actions are file-logged by the UI layer), and the
Monitoring screen gains a persistent-log explorer. One shared
`redact_mapping` (`monitoring/redaction.py`) now backs logger, traces,
and UI. End-to-end tests (`tests/test_end_to_end.py`) run the real stack
(spawned MCP server + sync client + agent + approvals, scripted LLM)
against an isolated DB — including DB-row verification for the approval
flow, cross-actor approval-theft denial, identity pinning vs server RBAC,
invalid-argument executor rejection, unknown-policy honesty, and
graceful unavailable-server handling. Live Ollama end-to-end remains a
manual smoke step (documented per phase) to keep CI fast/offline.

---

## 14. Security principles

- The LLM never directly accesses or modifies the database — only MCP tools do.
- Identity comes from the authenticated session, never from LLM-supplied IDs.
- Authorization is enforced at the server/service layer (RBAC, Section 11).
- Write operations require verified, single-use, payload-bound human approval;
  the LLM can never approve its own calls (Section 10).
- Sensitive tool inputs/outputs are redacted in monitoring/logs.
- Secrets live in `.env` / Streamlit secrets, never in source code; `.env`,
  `*.db`, and `.streamlit/secrets.toml` are gitignored.
- Never fabricate employee records or HR policy information; unknown questions
  get an honest "no match" response, not a hallucinated answer.
- Prefer official SDKs and documented APIs; pin dependency versions.

---

## 15. Development roadmap

Built bottom-up, one verified phase at a time. Do not generate the entire
project in one go — it is harder to debug and validate. Recommendation:
start with the MCP server before the AI agent; make the employee/leave tools
work independently, then connect the MCP client, then integrate Qwen 2.5.
This makes it easy to distinguish an MCP problem from an LLM problem from a
business-logic problem.

| Phase | Scope | Status |
|---|---|---|
| 1 — Environment setup | Python venv, dependencies (`requirements.txt`), project structure, `.env.example` | ✅ Done |
| 2 — Database & business services | SQLite schema, seed data, employee/leave/policy services, unit tests | ✅ Done (`config/settings.py`, `database/`, `services/`, `policies/*.md`, 46 tests) |
| 3 — MCP server | 10 HR tools, schemas + validation, tested independently | ✅ Done (`mcp_server/`, FastMCP/stdio, 32 MCP tests; stdio client smoke-verified) |
| 4 — MCP client | Dynamic tool discovery and execution over an MCP-supported transport | ✅ Done (`mcp_client/`, stdio; `ToolRegistry` + validating executor, async + sync facades, 16 tests incl. real-server integration) |
| 5 — Agent + Ollama/Qwen | Orchestration, tool selection/calling (exact model tag tested first), multi-turn conversation, error handling | ✅ Done (`agent/` + `config/model_config.py`; tag behavior verified live — coder needs adapters, llama3.2 native; 25 tests + live smoke) |
| 6 — Human-in-the-loop approval | Approval preview, payload-bound single-use approval state, execute writes only after approval | ✅ Done (`approvals/ApprovalManager` + agent pending/approve/reject flow, 13 tests + live smoke; UI buttons in Phase 7) |
| 7 — Streamlit UI | Chat, dashboard, approval center, monitoring | ✅ Done (`app.py`; session actor picker, lazy MCP connect, real Approve/Reject, redacted traces; 8 tests incl. AppTest + headless launch verified) |
| 8 — Testing & validation | Unit, MCP integration, tool-selection, end-to-end, authorization/security, edge-case tests | ✅ Done (`monitoring/` logger+traces+redaction, `test_end_to_end.py` real-stack suite + `test_monitoring.py`; 160 tests total, live logging smoke verified) |
| 9 — Documentation & finalization | Architecture docs, setup, tool contracts, screenshots/examples, GitHub-ready repo | ✅ Done (`examples/` demos + `docs/EXAMPLES.md` real transcripts, endpoints/troubleshooting in README + §18, consistency sweep) |

> What you should learn at each stage: Python architecture → SQLite/SQL → MCP
> fundamentals → MCP client communication → Ollama/Qwen → agentic tool
> selection → human-in-the-loop → Streamlit → pytest → observability.

---

## 16. Testing scenarios

*(Phase 2 + 3 + 4 + 5 + 6 tests implemented — `tests/test_database.py`,
`test_employee_service.py`, `test_leave_service.py`, `test_policy_service.py`,
`test_employee_tools.py`, `test_leave_tools.py`, `test_policy_tools.py`,
`test_mcp_server.py`, `test_mcp_client.py`, `test_agent.py`,
`test_approvals.py`, `test_ui.py`, `test_monitoring.py`,
`test_end_to_end.py`; 160 passing.)* Use
isolated test databases (per-test temp SQLite file) and mock LLM responses
where appropriate. MCP tools are tested in-process via FastMCP
`call_tool`/`list_tools` against the isolated DB with an injected actor;
the MCP client is tested with a fake duck-typed session plus real stdio
integration tests against a spawned server; the agent is tested with a
scripted fake LLM + fake tool caller (the live Ollama smoke test is run
manually, not in pytest, to keep the suite fast/offline).

| Test scenario | Expected result |
|---|---|
| Ask for leave balance | Correct balance retrieved |
| Ask for employee details | Correct, authorized profile retrieved |
| Search HR policy | Relevant policy returned, with source reference |
| Submit leave request | Approval requested **before** execution |
| Reject leave approval | No leave submission |
| Approve leave request | Leave request submitted exactly once |
| Invalid employee ID | Appropriate error |
| Insufficient leave balance | Request rejected |
| Unauthorized employee lookup | Access denied |
| Unknown HR question | No fabricated response |
| MCP server unavailable | Graceful error |
| Invalid tool arguments | Validation error |

Test suites (all implemented): `test_database.py`, `test_employee_service.py`,
`test_leave_service.py`, `test_policy_service.py`, `test_employee_tools.py`,
`test_leave_tools.py`, `test_policy_tools.py`, `test_mcp_server.py`,
`test_mcp_client.py`, `test_agent.py` (incl. tool-selection and
approval-workflow tests), `test_approvals.py`, `test_ui.py`,
`test_monitoring.py`, `test_end_to_end.py` — 160 tests total.

---

## 17. Current status and first milestone

**Today:** Phases 1–9 complete — venv, pinned dependencies, directory
skeleton, `.env.example`; SQLite schema (7 tables) with fictional seed data
(5 employees, 3 departments, 15 leave balances, 3 leave requests, 3 policies
in `data/hr.db`); `EmployeeService` / `LeaveService` / `PolicyService` with
RBAC enforced via an `Actor` (authenticated session identity); sample policy
documents in `policies/`; MCP server exposing 10 HR tools (Phase 3); MCP
client with dynamic discovery/execution over stdio (Phase 4); agent with
Ollama/Qwen tool selection (validated cascade), identity pinning, and
multi-turn conversation (Phase 5); human-in-the-loop approval for writes
(payload-bound single-use tokens, Phase 6); Streamlit UI with chat,
dashboard, approval center, and monitoring (Phase 7); persistent
structured execution logging + end-to-end/security validation suite
(Phase 8); documentation/finalization with runnable examples and real
run transcripts (Phase 9); 160 tests passing
(`python -m pytest tests -q`).
Re-seed anytime with `python -m database.seed_data --force`.

**Future enhancements (post-roadmap):** real user authentication for the
UI session actor, persisting approvals/logging beyond one process, GPU
inference tuning, and screenshots captured from a browser session.

**Milestone 1 target outcome** (before advanced features):

- [x] Ollama successfully runs Qwen 2.5 (qwen2.5-coder tested live, Phase 5)
- [x] MCP server starts successfully (Phase 3)
- [x] MCP client connects to the server (Phase 4, stdio)
- [x] Client dynamically discovers HR tools (Phase 4, no hardcoded list)
- [x] Employee information tool executes successfully (Phase 3/4 tests)
- [x] Leave balance is retrieved from SQLite (via MCP tool, Phase 3/4 tests)
- [x] AI generates a natural-language response (Phase 5 live smoke: balance/policy Q&A via tools)
- [x] Streamlit displays the result (Phase 7 `app.py`, headless-verified)

Once this works, extend the same architecture to leave submission, approval
workflows, policy retrieval, and monitoring. For portfolio strength, keep the
project reproducible and include architecture diagrams, MCP tool-execution
screenshots, test results, and a detailed README.

---

## 18. Troubleshooting / FAQ

| Symptom | Likely cause / fix |
|---|---|
| `ollama list` hangs or errors on first run | Ollama wasn't running; the command auto-starts the server and checks for updates — wait a few seconds, then retry |
| Agent gets no/poor tool calls | The exact Qwen 2.5 tag may lack native tool calling — test the tag (Phase 5) and use the structured-output fallback adapter |
| `ModuleNotFoundError` for `mcp`/`streamlit` | Virtualenv not activated or dependencies not installed — re-run `pip install -r requirements.txt` inside `.venv` |
| Database file missing/locked | `DATABASE_PATH` points elsewhere, or a stale `*.db-journal` exists — check `.env`, delete the journal, re-seed (Phase 2) |
| MCP server unavailable in UI | Server process not started — start it first; the client must fail gracefully, not crash (Sections 13/16) |
| Browser: "can't connect to localhost:8501" | Streamlit isn't running (the Phase 7 headless verification server was stopped). Run `python -m streamlit run app.py`, wait for "You can now view your Streamlit app", then open http://localhost:8501; verify with `GET /_stcore/health` |
| Ollama request timed out (120s/300s) | Cold model load after idle (default 5-min unload) + CPU inference of a 7B model. Defaults now: `OLLAMA_TIMEOUT_SECONDS=300`, `OLLAMA_KEEP_ALIVE=24h`, `OLLAMA_MAX_OUTPUT_TOKENS=512`, plus agent warm-up on connect. First question after a restart can still take ~30–60s — retry |
| First `ollama` CLI command takes ~10–20s with red log lines | Normal first-run: the CLI auto-starts the server, cleans up any prior process, and checks for updates; PowerShell echoes stderr as errors (harmless). The app uses the HTTP API (`/api/chat`), not the CLI |
| Policy answers look invented | Policy retrieval must cite documents and refuse unsupported claims (Module 4); check `POLICIES_DIR` and document content |

---

## 19. Glossary

| Term | Meaning |
|---|---|
| MCP (Model Context Protocol) | Protocol between the AI application and external tools; exposes tools with names, descriptions, and input schemas |
| MCP client / server | Client (in the agent app) discovers and invokes tools; server hosts the Python tool implementations |
| Agent | Python orchestration layer: intent analysis, tool selection, argument preparation, response generation |
| Ollama | Local LLM inference server (`localhost:11434`) serving Qwen 2.5 |
| Tool calling | Model selecting a tool + arguments; if unsupported natively, replaced by a validated structured-output adapter |
| Human-in-the-loop | Explicit user approval gate before any sensitive write operation executes |
| RBAC | Role-based access control (employee / manager / HR administrator) |

---

## Appendix A — Master prompt for an AI coding agent

> Copy the block below into an AI coding assistant (Cursor, Claude Code,
> Windsurf, GitHub Copilot, …) as its initial project instruction. It is the
> authoritative build specification; Sections 1–19 above are its human-readable
> companion.

```text
MASTER PROJECT INSTRUCTION — AI-Powered Employee HR Assistant Using MCP

1. Your Role
Act as a Senior Python Developer, Agentic AI Engineer, MCP Architect, and
Software Solution Architect. You are responsible for designing and implementing
a complete, modular, maintainable AI-powered HR assistant. Do not generate the
entire application in one attempt. Work incrementally through the development
phases, validate each component, and maintain working code throughout.

2. Project Objective
Build an Agentic AI-powered Employee HR Assistant that allows employees to
interact with HR systems using natural language. It must support: employee
information retrieval; leave balance inquiries; leave request submission;
leave history retrieval; leave request status checks; HR policy retrieval and
question answering; manager and department information retrieval. The
application must use MCP for communication between the AI agent and external
business tools.

3. Technology Stack
Python; Ollama for locally hosted LLM inference; Qwen 2.5 as the language
model; MCP Python SDK; Streamlit frontend; SQLite; pytest. Prefer official
SDKs and documented APIs. Pin compatible dependency versions in
requirements.txt.

4. Architecture Requirements
Implement independent components: Streamlit frontend; Python AI agent; Ollama
LLM integration; MCP client; MCP server; employee management service; leave
management service; HR policy retrieval service; database layer; human
approval management; execution monitoring and logging. Maintain clear
separation between presentation, orchestration, tool execution, business
logic, and data access.

5. MCP Requirements
The MCP server must expose: get_employee_details, search_employees,
get_manager_details, get_leave_balance, get_leave_history,
submit_leave_request, cancel_leave_request, get_leave_request_status,
search_hr_policies, get_policy_details. Every tool: name, description, input
schema, parameter validation, business logic, structured output, error
handling. The MCP client must: connect to the server; discover tools
dynamically; retrieve descriptions/schemas; make definitions available to the
agent; invoke selected tools; process structured responses; handle connection
failures and execution errors. Do not hardcode the mapping of every user
question to a specific tool.

6. Agentic AI Requirements
The agent must: receive natural-language questions; understand intent;
identify whether external data/a tool is required; discover relevant MCP
tools; select the appropriate tool; prepare valid arguments; invoke the tool;
process the response; generate a natural-language answer. Support multi-turn
conversations. Use Qwen 2.5 through Ollama — first verify the exact model
variant and its tool-calling support; implement a structured-output fallback
if necessary. The LLM must not directly access or modify the database.

7. Human-in-the-Loop Requirements
Human approval for all sensitive write operations. For leave requests:
understand the request; retrieve authenticated employee identity; validate
dates and leave type; check leave balance and policies; prepare a preview;
ask for explicit approval; execute the MCP write operation only after
approval; return the request ID and result. Approval must be verified
server-side, tied to the exact payload, authenticated user, and a single-use
state. The LLM must never approve its own tool calls.

8. Database Requirements
Tables: employees, departments, leave_balances, leave_requests, hr_policies,
approvals, audit_logs. Fictional seed data for testing. Separate service and
repository layers. Authentication and RBAC for employees, managers, and HR
administrators. Employees must not access other employees' private
information without authorization.

9. Streamlit Requirements
Screens: AI Chat Assistant; Employee Dashboard; Leave Management; Approval
Center; Agent Execution Monitoring (query, detected intent, selected tool,
redacted arguments, execution status, response summary, duration, approval
status). Do not expose internal chain-of-thought reasoning.

10. Logging and Error Handling
Structured application logs. Handle: Ollama connection failures; MCP server
connection failures; tool discovery failures; invalid tool arguments;
database errors; authorization failures; model timeouts; unexpected LLM
responses. Never silently ignore errors or report success when an operation
failed.

11. Testing Requirements
pytest: unit tests for business services and MCP tools; MCP client
integration tests; agent tool-selection tests; human approval workflow tests;
database validation tests; end-to-end tests. Use isolated test databases and
mock LLM responses where appropriate.

12. Development Approach
Follow this exact sequence: (1) environment setup and dependencies; (2)
database design and sample data; (3) employee, leave and policy business
services; (4) MCP server implementation; (5) MCP client and dynamic tool
discovery; (6) Ollama and Qwen 2.5 integration; (7) agent orchestration and
tool calling; (8) human-in-the-loop approval workflow; (9) Streamlit
dashboard; (10) logging, monitoring and tracing; (11) unit, integration and
end-to-end testing; (12) documentation and final validation.
(Note: README.md consolidates this into 9 phases — see Section 15.)

13. Rules for Development
Do not put the entire application in one Python file. Follow clean code and
modular architecture. Avoid unnecessary abstractions. Do not hardcode employee
information in business logic. Never fabricate employee records or HR policy
information. Never bypass authorization checks. Never execute sensitive write
operations without approval. Keep configuration separate from code. Store
secrets outside source code. Write tests alongside each module. Keep
requirements.txt updated. Document every important architectural decision. Do
not overwrite existing working code without understanding its dependencies.

14. Execution Instructions
Start by analyzing the requirements and creating: detailed technical
architecture; project folder structure; database schema; MCP tool
specifications; dependency list; phase-wise implementation plan. Do not
immediately generate all application files. After the initial analysis, begin
Phase 1. For each phase: explain what is being implemented; create the
required files; explain each file's responsibility; run relevant tests; fix
errors before proceeding; show execution commands; confirm expected output;
update README.md; maintain a checklist of completed and pending tasks.

Goal: a fully functional, locally runnable Agentic AI HR Assistant with MCP
integration, dynamic tool discovery, controlled tool execution, human approval
and monitoring.
```

---

## Appendix B — Example conversations

| User asks | Expected behaviour |
|---|---|
| "How many casual leaves do I have?" | `get_leave_balance` → *"You currently have 8 Casual Leave days available (12 total, 4 used)."* |
| "Apply for leave from January 5 to January 7" | Validate → approval preview → on Approve: `submit_leave_request` → returns request ID; on Reject: nothing submitted |
| "Show me the maternity leave policy" | `search_hr_policies` / `get_policy_details` → policy text with source reference |
| "Who is the manager of employee EMP102?" | `get_manager_details` → manager profile (subject to authorization) |
| "What is the work-from-home policy?" | Policy search → cited answer |
| "Show my previous leave requests" | `get_leave_history` → request list |
| (Unknown / unsupported question) | Honest no-match response — no fabricated information |

---

*End of technical documentation. See [`README.md`](../readme.md) for the
concise overview and setup steps.*
