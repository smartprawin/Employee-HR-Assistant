# AI-Powered Employee HR Assistant Using MCP

An agentic AI HR assistant that lets employees interact with HR systems in natural
language — e.g. *"How many leave days do I have remaining?"*, *"Apply for leave from
January 5 to January 7"*, *"Show me the maternity leave policy"* — instead of
navigating multiple HR portals.

The LLM decides **which** tool is relevant; the actual operation is executed by
Python tools through the **Model Context Protocol (MCP)**. The LLM never directly
modifies database records, and sensitive write operations require explicit human
approval before execution.

> 📘 **Full technical documentation:** [docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md)
> — architecture, MCP tool contracts, database design, agent workflow, approval
> flow, development roadmap, testing scenarios, and the master project prompt.

## Technology stack

| Component | Technology |
|---|---|
| Programming | Python 3.13 |
| AI model | Qwen 2.5 (local) |
| Local inference | Ollama |
| Tool integration | MCP (Python SDK) |
| Frontend | Streamlit |
| Database | SQLite |
| Testing | pytest |

Exact verified dependency versions are pinned in [`requirements.txt`](requirements.txt).

## Project structure

```
app.py                  # Streamlit entry point (Phase 7)
config/                 # settings, model configuration
agent/                  # LLM client, tool selection, conversation manager
mcp_client/             # MCP client, tool discovery, tool executor
mcp_server/             # MCP server + employee/leave/policy/approval tools
services/               # employee, leave, policy business services
database/               # connection, models, schema, seed data
policies/               # HR policy documents
approvals/              # human-in-the-loop approval manager
monitoring/             # execution logger, trace manager
tests/                  # pytest suites
data/                   # local SQLite database (gitignored)
docs/
└── TECHNICAL_DOCUMENTATION.md   # complete technical reference
```

## MCP tools

Exposed by the MCP server (see technical documentation for contracts/schemas):

`get_employee_details` · `search_employees` · `get_manager_details` ·
`get_leave_balance` · `get_leave_history` · `submit_leave_request` (write) ·
`cancel_leave_request` (write) · `get_leave_request_status` ·
`search_hr_policies` · `get_policy_details`

## Development roadmap

Built bottom-up, one verified phase at a time:

1. ~~**Phase 1 — Environment setup**~~ ✅ done: Python venv, dependencies, project structure
2. ~~**Phase 2 — Database & business services**~~ ✅ done: SQLite schema, fictional seed data, employee/leave/policy services with RBAC, 46 unit tests
3. ~~**Phase 3 — MCP server**~~ ✅ done: FastMCP server (`mcp_server/`, stdio) exposing all 10 HR tools with schemas/validation and structured success/error envelopes, 32 MCP tests (78 total passing)
4. ~~**Phase 4 — MCP client**~~ ✅ done: stdio client (`mcp_client/`) with dynamic tool discovery (no hardcoded tools), schema-validated execution with structured results and graceful errors, async + sync facades, 16 client tests (94 total passing)
5. ~~**Phase 5 — Agent + Ollama/Qwen**~~ ✅ done: custom agent (`agent/`) with Ollama client, dynamic validated tool selection (native `tool_calls` → content-JSON adapter → structured-output adapter; verified `qwen2.5-coder` needs the adapters, `llama3.2` works natively), session-identity pinning, multi-turn conversation, graceful LLM/tool errors, writes blocked pending Phase 6 approval; 25 agent tests (119 total passing) + live end-to-end smoke verified
6. ~~**Phase 6 — Human-in-the-loop approval**~~ ✅ done: `approvals/ApprovalManager` — payload-bound (SHA-256), owner-only, single-use, expiring approval tokens; agent returns a preview (`pending_approval`) and executes writes only on explicit human approve (exactly once), reject guarantees no execution; 13 approval tests (132 total passing) + live smoke verified
7. **Phase 7 — Streamlit UI** (chat, dashboard, approval center, monitoring)
8. **Phase 8 — Testing & validation**
9. **Phase 9 — Documentation & finalization**

## Getting started (Phase 6 — current status)

**Prerequisites:** Python 3.10+, [Ollama](https://ollama.com) installed.

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment (copy the example, adjust model name if needed)
Copy-Item .env.example .env

# 4. Verify the environment
.\.venv\Scripts\python.exe -c "import streamlit, mcp, httpx, pytest, sqlite3; print('Environment OK')"

# 5. Create + seed the local SQLite database (fictional data; --force re-seeds)
.\.venv\Scripts\python.exe -m database.seed_data --force

# 6. Run the tests (Phase 2 services + Phase 3 MCP tools)
.\.venv\Scripts\python.exe -m pytest tests -q

# 7. (Optional) run the MCP server standalone over stdio
#    Actor for RBAC comes from HR_ACTOR_ID/HR_ACTOR_ROLE env (default EMP104/hr_admin).
.\.venv\Scripts\python.exe -m mcp_server.server

# 8. (Optional) smoke-test the Phase 4 MCP client (discovers tools + runs one call)
.\.venv\Scripts\python.exe -m mcp_client.client

# 9. Ask the Phase 5 agent a question (needs Ollama running + model pulled, step 3 in docs below)
.\.venv\Scripts\python.exe -m agent.hr_agent "How many casual leaves do I have?"
```

**LLM model:** a Qwen 2.5 model must be available in Ollama before Phase 5, e.g.:

```powershell
ollama pull qwen2.5-coder:latest   # or qwen2.5:7b — exact tag's tool-calling support is tested in Phase 5
ollama list
```

> Note: if Ollama isn't running, the first `ollama` command auto-starts the
> server (and checks for updates), which takes a few seconds.

## Configuration

All configuration is via environment variables — see [`.env.example`](.env.example):

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint |
| `OLLAMA_MODEL` | `qwen2.5-coder:latest` | Model tag used by the agent |
| `DATABASE_PATH` | `data/hr.db` | SQLite database file |
| `POLICIES_DIR` | `policies` | HR policy documents directory |
| `HR_ACTOR_ID` / `HR_ACTOR_ROLE` | `EMP104` / `hr_admin` | Phase 3 standalone MCP server actor (RBAC identity; Phase 7 session replaces it) |

Never commit `.env` — it is gitignored.

## Documentation

- 📘 [Technical Documentation](docs/TECHNICAL_DOCUMENTATION.md) — complete spec:
  objectives, functional modules, system architecture & request flow, folder
  structure, MCP tool specifications, agentic workflow, human-in-the-loop
  approval, database design & RBAC, Streamlit screens, step-by-step roadmap,
  testing scenarios, master prompt, and first-milestone checklist.
