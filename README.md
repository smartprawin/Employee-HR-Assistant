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
> 🎬 **Runnable examples with real output:** [docs/EXAMPLES.md](docs/EXAMPLES.md) + [`examples/`](examples/)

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
mcp_server/             # MCP server + employee/leave/policy tools
services/               # employee, leave, policy business services
database/               # connection, models, schema, seed data
policies/               # HR policy documents
approvals/              # human-in-the-loop approval manager
monitoring/             # execution logger, trace manager, redaction
examples/               # runnable demos (MCP client + agent approval flow)
tests/                  # pytest suites (160 tests)
data/                   # local SQLite database (gitignored)
logs/                   # execution logs (gitignored, created at runtime)
docs/
├── TECHNICAL_DOCUMENTATION.md   # complete technical reference
└── EXAMPLES.md                  # real run transcripts
```

## Architecture & endpoints

```
Streamlit UI (app.py) ──▶ HRAgent (agent/) ──▶ Ollama (LLM tool selection)
                              │
                              └──▶ MCP client ──stdio──▶ MCP server ──▶ services ──▶ SQLite / policies/
                                   writes gated by approvals/ApprovalManager (human approve/reject)
```

| Endpoint | Transport | Purpose |
|---|---|---|
| `http://localhost:8501/` | HTTP (Streamlit) | The UI: chat, dashboard, approval center, monitoring |
| `http://localhost:8501/_stcore/health` | HTTP | Streamlit health check |
| `POST http://localhost:11434/api/chat` | HTTP (Ollama) | LLM chat + tool calling (agent) |
| `GET http://localhost:11434/api/tags` | HTTP (Ollama) | Model list / health check |
| `GET http://localhost:11434/api/ps` | HTTP (Ollama) | Loaded-model diagnostics |
| MCP server (`python -m mcp_server.server`) | **stdio JSON-RPC** (no HTTP) | `initialize`, `tools/list`, `tools/call` for the 10 HR tools |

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
7. ~~**Phase 7 — Streamlit UI**~~ ✅ done: `app.py` with AI chat, employee dashboard, approval center (real Approve/Reject wired to Phase 6), and monitoring traces (redacted); demo actor picker keeps agent + server RBAC in sync; 8 UI tests (140 total passing)
8. ~~**Phase 8 — Testing & validation**~~ ✅ done: persistent structured execution logger + trace manager (`monitoring/`, redacted JSONL in `logs/`), end-to-end suite against the real MCP server (approval flow writes exactly once, cross-actor approval theft denied, identity pinning + RBAC, invalid-args, unavailable-server grace), 18 new tests (160 total passing) + live logging smoke
9. ~~**Phase 9 — Documentation & finalization**~~ ✅ done: runnable `examples/` + [`docs/EXAMPLES.md`](docs/EXAMPLES.md) with real captured output, endpoints/architecture documented here and in the technical docs, troubleshooting for the common live-setup issues (Ollama cold-load timeouts, Streamlit not running), repo-wide consistency sweep

## Getting started (all phases complete)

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

# 6. Run the full test suite (160 tests, offline — no Ollama needed)
.\.venv\Scripts\python.exe -m pytest tests -q

# 7. (Optional) run the MCP server standalone over stdio
#    Actor for RBAC comes from HR_ACTOR_ID/HR_ACTOR_ROLE env (default EMP104/hr_admin).
.\.venv\Scripts\python.exe -m mcp_server.server

# 8. (Optional) smoke-test the Phase 4 MCP client (discovers tools + runs one call)
.\.venv\Scripts\python.exe -m mcp_client.client

# 9. Ask the Phase 5 agent a question (needs Ollama running + model pulled, step 3 in docs below)
.\.venv\Scripts\python.exe -m agent.hr_agent "How many casual leaves do I have?"

# 10. Launch the Phase 7 Streamlit UI (chat, dashboard, approval center, monitoring)
.\.venv\Scripts\python.exe -m streamlit run app.py
#     then open http://localhost:8501 — pick an actor in the sidebar,
#     chat, and approve/reject any pending writes in the Approval Center.
```

**LLM model:** pull a Qwen 2.5 model into Ollama:

```powershell
ollama pull qwen2.5-coder:latest
```

> Verified model behavior (Phase 5): `qwen2.5-coder:latest` emits tool calls
> as JSON in message content (the agent's adapters handle this);
> `llama3.2:latest` returns native structured `tool_calls`. Either works via
> `OLLAMA_MODEL`.
>
> Note: if Ollama isn't running, the first `ollama` command auto-starts the
> server and can take ~10–20s (longer in PowerShell, which echoes its stderr
> startup logs as errors — harmless). The model itself unloads after idle
> unless kept alive; this project sets `OLLAMA_KEEP_ALIVE=24h` and a 300s
> timeout by default because CPU inference + cold load can take minutes.

## Configuration

All configuration is via environment variables — see [`.env.example`](.env.example):

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama endpoint |
| `OLLAMA_MODEL` | `qwen2.5-coder:latest` | Model tag used by the agent |
| `DATABASE_PATH` | `data/hr.db` | SQLite database file |
| `POLICIES_DIR` | `policies` | HR policy documents directory |
| `HR_ACTOR_ID` / `HR_ACTOR_ROLE` | `EMP104` / `hr_admin` | Standalone MCP server / agent actor (RBAC identity; the UI's sidebar picker overrides per session) |
| `OLLAMA_TIMEOUT_SECONDS` | `300` | Per-request LLM timeout (CPU + cold load can be slow) |
| `OLLAMA_KEEP_ALIVE` | `24h` | How long Ollama keeps the model loaded |
| `OLLAMA_MAX_OUTPUT_TOKENS` | `512` | Cap on LLM output length (`num_predict`) |
| `EXECUTION_LOG_PATH` | `logs/executions.jsonl` | Persistent execution log (Phase 8) |

Never commit `.env` — it is gitignored.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Firefox/browser: "can't connect to localhost:8501" | Streamlit isn't running. Start it: `.\.venv\Scripts\python.exe -m streamlit run app.py`, wait for "You can now view your Streamlit app", then open http://localhost:8501. Check `http://localhost:8501/_stcore/health` returns `ok`. |
| "AI service is unavailable… timed out after 120s/300s" | Ollama/model cold load on CPU. Ensure Ollama is running (`curl http://localhost:11434/api/tags`), keep defaults `OLLAMA_TIMEOUT_SECONDS=300`, `OLLAMA_KEEP_ALIVE=24h`; first question after idle can take ~30–60s — just retry. |
| First `ollama` command is slow/noisy | It auto-starts the server (~10–20s) and PowerShell echoes stderr logs as red errors — harmless. Subsequent calls are instant; the app uses the HTTP API, not the CLI. |
| Agent answers without using tools / poor tool calls | The model tag matters: `qwen2.5-coder` needs the content-JSON adapter (built in); `llama3.2` works natively. See docs Section 9. |
| Approval Center empty | Approvals are created by asking chat for a write (submit/cancel leave) in the same session/actor; they expire after 300s. |
| Database locked/missing | Check `DATABASE_PATH`, delete stale `*.db-journal`, re-seed with `python -m database.seed_data --force`. |

## Documentation

- 📘 [Technical Documentation](docs/TECHNICAL_DOCUMENTATION.md) — complete spec:
  objectives, functional modules, system architecture & request flow, folder
  structure, MCP tool specifications, agentic workflow, human-in-the-loop
  approval, database design & RBAC, Streamlit screens, step-by-step roadmap,
  testing scenarios, master prompt, and first-milestone checklist.
