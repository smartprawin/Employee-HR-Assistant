# Examples — real runs, real output

Captured 2026-12-20/21 on this repo (Python 3.13, Ollama 0.31.1,
`qwen2.5-coder:latest`, seeded fictional DB). Server-side log lines
(`Processing request of type ...`) are Ollama/MCP server stderr chatter
and are omitted.

## 1. MCP client without an LLM — `examples/mcp_client_demo.py`

```powershell
.\.venv\Scripts\python.exe examples\mcp_client_demo.py
```

```text
Discovered 10 tools:
  [WRITE] cancel_leave_request - required: ['request_id']
  [read-only] get_employee_details - required: ['employee_id']
  [read-only] get_leave_balance - required: ['employee_id']
  [read-only] get_leave_history - required: ['employee_id']
  [read-only] get_leave_request_status - required: ['request_id']
  [read-only] get_manager_details - required: ['employee_id']
  [read-only] get_policy_details - required: ['policy_id']
  [read-only] search_employees - required: none
  [read-only] search_hr_policies - required: ['query']
  [WRITE] submit_leave_request - required: ['leave_type', 'start_date', 'end_date']

get_leave_balance(EMP101, Casual Leave) ->
  {'success': True, 'tool': 'get_leave_balance', 'employee_id': 'EMP101',
   'leave_type': 'Casual Leave', 'total_leave': 12, 'used_leave': 4, 'available_leave': 8}

search_hr_policies('maternity leave') -> count: 2
  - leave-policy: Leave Policy (score 23)
  - employee-handbook: Employee Handbook (score 1)
```

## 2. Agent question + approval-gated write — `examples/agent_demo.py`

Needs Ollama running with a Qwen model pulled. Note the write does
**not** execute until the explicit approval call:

```powershell
.\.venv\Scripts\python.exe examples\agent_demo.py
```

```text
Q: How many casual leaves do I have?
A: You have 10 casual leaves available.  [tool=get_leave_balance via content_json]

Q: Apply for casual leave from 2028-01-05 to 2028-01-07
A: This is a write operation and needs your approval before it runs.
Preview: submit_leave_request(leave_type='Casual Leave', start_date='2028-01-05', end_date='2028-01-07')
Requested by: EMP102 | Expires in 300s
Nothing has been executed yet. Approve or reject this request to continue (...).
Status: pending_approval (nothing executed yet)

[Human approves in the Approval Center / code:]
A: Your casual leave request has been submitted successfully with a request ID of 4. ...
Executed: tool=submit_leave_request success=True
```

## 3. One-shot agent CLI

```powershell
.\.venv\Scripts\python.exe -m agent.hr_agent "How many casual leaves do I have?"
```

## 4. Streamlit UI

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
# open http://localhost:8501
```

Screens: 💬 AI Chat · 📊 Dashboard (profile, balance cards, history table) ·
✅ Approval Center (pending writes with Approve/Reject buttons) ·
🔍 Monitoring (session traces + persistent log explorer).

> UI screenshots: run the app locally and capture from the browser —
> terminal transcripts above cover the logic-level flows those screens wrap.

## 5. Execution log sample (`logs/executions.jsonl`, Phase 8)

```json
{"timestamp": "2026-12-21T00:31:38", "actor": "EMP101", "action": "chat",
 "query": "How many casual leaves do I have?", "tool": "get_leave_balance",
 "status": "completed", "success": true, "duration_ms": 10613,
 "detail": {"selection_source": "content_json", "tool_error_type": null, "approval_status": "completed"}}
```

## 6. Resetting demo data

The agent demo submits a real (fictional) leave request into `data/hr.db`.
Re-seed anytime:

```powershell
.\.venv\Scripts\python.exe -m database.seed_data --force
```
