The objective is to give your AI coding assistant (Cursor, Claude Code, Windsurf, GitHub Copilot, or another AI development tool) a complete project specification so it understands:
1. What we are building.
2. Why we are building it.
3. How the architecture should work.
4. Which technologies should be used.
5. How MCP client-server communication should work.
6. How the AI should discover and execute tools dynamically.
7. How human approval should work.
8. How to implement and test everything step by step.
I'll structure this as a project blueprint that you can give directly to an AI coding agent.
Project blueprint: AI-Powered Employee HR Assistant Using MCP
Project overview
Development specification

AI HR Assistant
Agentic AI · Model Context Protocol · Local LLM
rankmi.com


Component	Technology
Programming	Python
AI Model	Qwen 2.5
Local inference	Ollama
Agent framework	Python-based custom agent
Tool integration	MCP
Frontend	Streamlit
Database	SQLite initially
Architecture	MCP Client–Server
1. Project objective
What are we building?

An AI-powered HR assistant that allows employees to interact with an HR system using natural language instead of navigating multiple HR portals.

For example, an employee should be able to ask:
- "How many leave days do I have remaining?"
- "Apply for leave from January 5 to January 7."
- "Show me the company's maternity leave policy."
- "Who is the manager of employee EMP102?"
- "What is the work-from-home policy?"
- "Show my previous leave requests."
The AI should understand the question, identify the appropriate MCP tool, execute it, retrieve information from the database or policy documents, and generate a meaningful response.

Important architectural principle: The LLM decides which tool is relevant, but the actual business operation is executed by Python tools through MCP. The LLM should never directly modify database records.
2. Functional modules
We should divide the application into six independent modules.
Module 1 – AI conversational assistant

- Accept employee questions in natural language.
- Maintain conversational context.
- Identify employee intent.
- Decide whether an MCP tool is required.
- Generate human-readable responses.
  Module 2 – Employee information management
- Retrieve employee profiles.
- Search employee information using employee ID.
- Retrieve department and manager information.
- Retrieve employee job details, subject to authorization.
  Module 3 – Leave management
- Check leave balance.
- Submit leave requests.
- View leave history.
- Check leave request status.
- Cancel pending leave requests.
- Require approval before submitting or cancelling requests.
  Module 4 – HR policy retrieval
- Retrieve HR policy documents.
- Search policies using natural language.
- Answer questions based on policy documents.
- Provide document references or source sections.
- Avoid generating unsupported policy information.
  Module 5 – MCP tool orchestration
- Connect MCP client to MCP server.
- Discover available tools dynamically.
- Retrieve tool descriptions and input schemas.
- Select the appropriate tool based on user intent.
- Execute tool calls and process responses.
- Handle execution errors.
  Module 6 – Monitoring and approvals
- Display agent execution history.
- Track tool discovery and execution.
- Show tool inputs and outputs with sensitive values redacted.
- Implement human approval workflows.
- Monitor errors and execution time.

3. System architecture
This is the architecture I recommend implementing.
medium.com


The application should follow this communication flow:
                 EMPLOYEE
                    |
                    v
             STREAMLIT UI
                    |
                    v
              PYTHON AGENT
                    |
                    v
              OLLAMA CLIENT
                    |
                    v
              QWEN 2.5 LLM
                    |
             Intent Analysis
                    |
             Tool Selection
                    |
                    v
               MCP CLIENT
                    |
             Tool Discovery
                    |
                    v
               MCP SERVER
                    |
       +------------+------------+
       |            |            |
       v            v            v
  Employee      Leave       HR Policy
   Tools        Tools         Tools
       |            |            |
       +------------+------------+
                    |
                    v
              DATA SOURCES
                    |
          +---------+---------+
          |                   |
          v                   v
       SQLite            Policy Files
          |
          v
     Structured Result
          |
          v
      MCP CLIENT
          |
          v
      PYTHON AGENT
          |
          v
      QWEN 2.5 LLM
          |
          v
      STREAMLIT UI


For leave submission and other sensitive operations, introduce an approval checkpoint between tool selection and execution.

Important distinction: MCP is the communication protocol between the AI application and external tools. It is not itself the AI agent or the reasoning engine.
4. Recommended project folder structure
Ask the AI coding agent to maintain a modular structure rather than putting everything into one Python file.
ai-hr-assistant/
│
├── app.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
│
├── config/
│   ├── settings.py
│   └── model_config.py
│
├── agent/
│   ├── hr_agent.py
│   ├── llm_client.py
│   ├── prompt_templates.py
│   ├── tool_selector.py
│   └── conversation_manager.py
│
├── mcp_client/
│   ├── client.py
│   ├── tool_discovery.py
│   └── tool_executor.py
│
├── mcp_server/
│   ├── server.py
│   ├── employee_tools.py
│   ├── leave_tools.py
│   ├── policy_tools.py
│   └── approval_tools.py
│
├── services/
│   ├── employee_service.py
│   ├── leave_service.py
│   └── policy_service.py
│
├── database/
│   ├── connection.py
│   ├── models.py
│   ├── schema.sql
│   └── seed_data.py
│
├── policies/
│   ├── leave_policy.md
│   ├── work_from_home_policy.md
│   └── employee_handbook.md
│
├── approvals/
│   └── approval_manager.py
│
├── monitoring/
│   ├── execution_logger.py
│   └── trace_manager.py
│
└── tests/
    ├── test_employee_tools.py
    ├── test_leave_tools.py
    ├── test_policy_tools.py
    ├── test_mcp_client.py
    ├── test_agent.py
    └── test_end_to_end.py


5. MCP tools to develop
This is one of the most important parts of the project.

We need to expose individual business operations as MCP tools.
Tool name	Purpose	Operation
get_employee_details	Retrieve employee profile	Read
search_employees	Search employees	Read
get_manager_details	Retrieve manager information	Read
get_leave_balance	Check available leave	Read
get_leave_history	Retrieve leave history	Read
submit_leave_request	Submit leave application	Write
cancel_leave_request	Cancel a leave request	Write
get_leave_request_status	Check request status	Read
search_hr_policies	Search policy documents	Read
get_policy_details	Retrieve policy information	Read
Each tool should have:
- Unique tool name.
- Clear description.
- Input JSON schema.
- Input validation.
- Business logic.
- Structured response.
- Error handling.
- Authorization checks.
Example of a tool contract:
get_leave_balance(    employee_id: str,    leave_type: str)


Expected response:
{
    "success": true,
    "employee_id": "EMP101",
    "leave_type": "Casual Leave",
    "total_leave": 12,
    "used_leave": 4,
    "available_leave": 8
}


The MCP server should expose these tools through the official Python MCP SDK.
6. Agentic AI workflow
We need to make the AI capable of dynamically selecting tools instead of hardcoding conditions for every question.

Consider this example:

Employee asks:

"How many casual leaves do I have?"

The expected execution flow:
1. Receive user query
   
   Streamlit captures the employee's question.
2. LLM reasoning
   
   Qwen 2.5 identifies the intent as leave balance retrieval.
3. Discover available tools
   
   MCP client retrieves the available tool definitions from the MCP server.
4. Select appropriate tool
   
   The LLM selects get_leave_balance.
5. Prepare tool arguments
   
   The agent obtains the authenticated employee ID and identifies Casual Leave.
6. Execute MCP tool
   
   MCP client invokes the corresponding server tool.
7. Retrieve database information
   
   The tool queries SQLite and returns structured results.
8. Generate final response
   
   Qwen 2.5 converts the structured result into a natural-language response.
Example final response:
HR AI Assistant

You currently have 8 Casual Leave days available.
- Total allocation: 12 days
- Used: 4 days
- Remaining: 8 days
  Retrieved from the employee leave management system.

Technical requirement: The agent must use Qwen 2.5's tool-calling capabilities or a controlled tool-selection adapter. Do not assume every Qwen 2.5 model variant supports native structured tool calls identically. Test the exact model tag in Ollama first. If native tool calling is unavailable, implement a validated structured-output adapter.
7. Human-in-the-loop approval workflow
This is important because an HR assistant should not execute every action automatically.

Example:

Employee: "Apply for casual leave for January 5 to January 7."

The agent should:
1. Identify the leave application intent.
2. Retrieve employee identity from the authenticated session.
3. Validate the leave dates.
4. Check leave balance and applicable rules.
5. Prepare a leave request.
6. Display the request to the employee.
7. Ask for explicit approval.
8. Execute the MCP write tool only after approval.
9. Return the leave request ID and submission status.
Leave request approval preview
Awaiting approval
Field	Value
Employee ID	EMP101
Leave type	Casual Leave
From	January 5
To	January 7
Duration	3 days
Illustrative approval screen, not an actual leave submission.
Approve requestReject

For the actual implementation, approval must be a real Streamlit interaction, not a decorative screen.

The backend must also verify that the approval belongs to the authenticated employee, matches the exact request payload, and has not already been used. Never allow the LLM to approve its own actions.
8. Database design
Initially, use SQLite to avoid unnecessary infrastructure complexity.

Recommended tables:
Table	Important fields
employees	employee_id, name, email, department_id, manager_id
departments	department_id, department_name
leave_balances	employee_id, leave_type, total_days, used_days
leave_requests	request_id, employee_id, leave_type, start_date, end_date, status
hr_policies	policy_id, title, category, document_path
approvals	approval_id, request_id, approver_id, status, approved_at
audit_logs	log_id, employee_id, action, timestamp, status
Use fictional employee records for development.

Also implement authentication and role-based access control:
- Employee: access own information and submit own requests.
- Manager: access permitted team information and approve requests.
- HR administrator: access authorized HR records and manage policies.
Do not rely on an employee ID supplied by the LLM as proof of identity. Derive identity from the authenticated session and enforce authorization at the server/service layer.
9. Streamlit dashboard
The frontend should have four main screens.


1. AI Chat

Employee conversations and HR queries.



2. Employee Dashboard

Profile, leave balances and request history.



3. Approval Center

Pending requests and approval actions.



4. Agent Monitoring

MCP tools, execution traces and error logs.


The monitoring screen should track:
- User query.
- Detected intent.
- Selected MCP tool.
- Tool input arguments (with sensitive information redacted).
- Tool execution status.
- Tool response.
- LLM response.
- Total execution duration.
- Approval status.
Do not expose chain-of-thought reasoning. Log operational events and concise decision summaries instead.
10. Development roadmap – step by step
I recommend building this in phases. Don't ask the coding agent to generate the entire project in one go. It will be harder to debug and validate.
Implementation roadmap
1. Phase 1 – Environment setup
   - Install Python and required dependencies.
   - Install Ollama.
   - Download and test Qwen 2.5.
   - Create the project structure.
   - Verify Streamlit and SQLite.
     Foundation
2. Phase 2 – Database and business logic
   - Create SQLite schema.
   - Insert sample employee records.
   - Develop employee services.
   - Develop leave services.
   - Develop policy retrieval services.
   - Write unit tests.
3. Phase 3 – MCP server
   - Initialize the MCP server.
   - Implement employee tools.
   - Implement leave tools.
   - Implement HR policy tools.
   - Add schemas and validation.
   - Test tools independently.
4. Phase 4 – MCP client
   - Establish client-server communication.
   - Connect using MCP-supported transport.
   - Implement tool discovery.
   - Retrieve tool definitions dynamically.
   - Execute tools and handle responses.
5. Phase 5 – Agent development
   - Integrate Ollama and Qwen 2.5.
   - Develop agent orchestration.
   - Implement tool selection.
   - Implement tool calling.
   - Add multi-turn conversation support.
   - Handle tool execution errors.
6. Phase 6 – Human approval
   - Build approval workflow.
   - Add approval preview.
   - Validate requests.
   - Implement approval tokens or equivalent server-side state.
   - Execute write operations only after approval.
7. Phase 7 – Streamlit application
   - Build conversational UI.
   - Build employee dashboard.
   - Build approval center.
   - Build monitoring dashboard.
   - Integrate backend components.
8. Phase 8 – Testing and validation
   - Unit testing.
   - MCP integration testing.
   - Agent tool-selection testing.
   - End-to-end testing.
   - Authorization and security testing.
   - Error and edge-case testing.
9. Phase 9 – Documentation and finalization
   - Document architecture.
   - Add setup instructions.
   - Add environment configuration.
   - Document MCP tool contracts.
   - Add screenshots and execution examples.
   - Prepare GitHub repository.

11. Testing scenarios
We should define test cases before development is complete.
Test scenario	Expected result
Ask for leave balance	Correct balance retrieved
Ask for employee details	Correct authorized profile retrieved
Search HR policy	Relevant policy returned
Submit leave request	Approval requested before execution
Reject leave approval	No leave submission
Approve leave request	Leave request submitted once
Invalid employee ID	Appropriate error
Insufficient leave balance	Request rejected
Unauthorized employee lookup	Access denied
Unknown HR question	No fabricated response
MCP server unavailable	Graceful error
Invalid tool arguments	Validation error
12. Master prompt to give your AI coding agent
This is the most important deliverable. Copy the following into your coding agent as its initial project instruction.
MASTER PROJECT INSTRUCTION
AI-Powered Employee HR Assistant Using MCP
1. Your Role
Act as a Senior Python Developer, Agentic AI Engineer, MCP Architect, and Software Solution Architect.

You are responsible for designing and implementing a complete, modular, maintainable AI-powered HR assistant.

Do not generate the entire application in one attempt. Work incrementally through the development phases, validate each component, and maintain working code throughout development.
2. Project Objective
Build an Agentic AI-powered Employee HR Assistant that allows employees to interact with HR systems using natural language.

The assistant must support:
- Employee information retrieval.
- Leave balance inquiries.
- Leave request submission.
- Leave history retrieval.
- Leave request status checks.
- HR policy retrieval and question answering.
- Manager and department information retrieval.
The application must use Model Context Protocol (MCP) for communication between the AI agent and external business tools.
3. Technology Stack
Use the following technologies:
- Python as the primary programming language.
- Ollama for locally hosted LLM inference.
- Qwen 2.5 as the language model.
- MCP Python SDK for client-server communication.
- Streamlit for the frontend.
- SQLite for initial database implementation.
- Pytest for automated testing.
Prefer official SDKs and documented APIs. Pin compatible dependency versions in requirements.txt.
4. Architecture Requirements
Implement the following independent components:
1. Streamlit frontend.
2. Python AI agent.
3. Ollama LLM integration.
4. MCP client.
5. MCP server.
6. Employee management service.
7. Leave management service.
8. HR policy retrieval service.
9. Database layer.
10. Human approval management.
11. Execution monitoring and logging.
Maintain clear separation between presentation, orchestration, tool execution, business logic, and data access.
5. MCP Requirements
Implement an MCP client-server architecture.

The MCP server must expose tools for:
- get_employee_details
- search_employees
- get_manager_details
- get_leave_balance
- get_leave_history
- submit_leave_request
- cancel_leave_request
- get_leave_request_status
- search_hr_policies
- get_policy_details
Every tool must include:
- Tool name.
- Description.
- Input schema.
- Parameter validation.
- Business logic.
- Structured output.
- Error handling.
The MCP client must:
- Connect to the MCP server.
- Discover available tools dynamically.
- Retrieve tool descriptions and schemas.
- Make the tool definitions available to the agent.
- Invoke the selected tools.
- Process structured tool responses.
- Handle connection failures and execution errors.
Do not hardcode the mapping of every user question to a specific tool.
6. Agentic AI Requirements
Develop an agent orchestration layer.

The agent must:
1. Receive natural-language questions.
2. Understand user intent.
3. Identify whether external data or a tool is required.
4. Discover relevant MCP tools.
5. Select the appropriate tool.
6. Prepare valid tool arguments.
7. Invoke the MCP tool.
8. Process the tool response.
9. Generate a natural-language answer.
Support multi-turn conversations.

Use Qwen 2.5 through Ollama. First verify the exact model variant and its tool-calling support. Implement a structured-output fallback if necessary.

The LLM must not directly access or modify the database.
7. Human-in-the-Loop Requirements
Implement human approval for all sensitive write operations.

For leave requests:
1. Understand the leave request.
2. Retrieve authenticated employee identity.
3. Validate dates and leave type.
4. Check leave balance and applicable policies.
5. Prepare a request preview.
6. Ask the employee for explicit approval.
7. Execute the MCP write operation only after approval.
8. Return the request ID and execution result.
Approval must be verified server-side, tied to the exact request payload, authenticated user and a single-use approval state.

The LLM must never approve its own tool calls.
8. Database Requirements
Create the following initial tables:
- employees
- departments
- leave_balances
- leave_requests
- hr_policies
- approvals
- audit_logs
Use fictional seed data for testing.

Implement database operations through separate service and repository layers.

Implement authentication and role-based authorization for employees, managers and HR administrators.

Employees must not access other employees' private information without authorization.
9. Streamlit Requirements
Build the following application screens:
- AI Chat Assistant.
- Employee Dashboard.
- Leave Management.
- Approval Center.
- Agent Execution Monitoring.
The monitoring screen must display:
- User query.
- Detected intent.
- Selected MCP tool.
- Tool arguments with sensitive data redacted.
- Execution status.
- Tool response summary.
- Execution duration.
- Approval status.
Do not expose internal chain-of-thought reasoning.
10. Logging and Error Handling
Implement structured application logs.

Handle:
- Ollama connection failures.
- MCP server connection failures.
- Tool discovery failures.
- Invalid tool arguments.
- Database errors.
- Authorization failures.
- Model timeouts.
- Unexpected LLM responses.
Never silently ignore errors or report successful execution when an operation failed.
11. Testing Requirements
Use pytest.

Implement:
- Unit tests for business services.
- Unit tests for MCP tools.
- MCP client integration tests.
- Agent tool-selection tests.
- Human approval workflow tests.
- Database validation tests.
- End-to-end tests.
Use isolated test databases and mock LLM responses where appropriate.
12. Development Approach
Follow this exact development sequence:

Phase 1: Environment setup and dependency installation.

Phase 2: Database design and sample data creation.

Phase 3: Employee, leave and policy business services.

Phase 4: MCP server implementation.

Phase 5: MCP client implementation and dynamic tool discovery.

Phase 6: Ollama and Qwen 2.5 integration.

Phase 7: Agent orchestration and tool calling.

Phase 8: Human-in-the-loop approval workflow.

Phase 9: Streamlit dashboard.

Phase 10: Logging, monitoring and execution tracing.

Phase 11: Unit, integration and end-to-end testing.

Phase 12: Documentation and final validation.
13. Rules for Development
- Do not put the entire application in one Python file.
- Follow clean code and modular architecture principles.
- Avoid unnecessary abstractions.
- Do not use hardcoded employee information in business logic.
- Never fabricate employee records or HR policy information.
- Never bypass authorization checks.
- Never execute sensitive write operations without approval.
- Keep configuration separate from application code.
- Store secrets outside source code.
- Write tests alongside each module.
- Keep requirements.txt updated.
- Document every important architectural decision.
- Do not overwrite existing working code without understanding its dependencies.
14. Execution Instructions
Start by analyzing the project requirements and creating:
1. Detailed technical architecture.
2. Project folder structure.
3. Database schema.
4. MCP tool specifications.
5. Dependency list.
6. Phase-wise implementation plan.
Do not immediately generate all application files.

After completing the initial analysis, begin Phase 1.

For each phase:
- Explain what is being implemented.
- Create the required files.
- Explain the responsibility of each file.
- Run relevant tests.
- Fix errors before proceeding.
- Show execution commands.
- Confirm the expected output.
- Update README.md.
Maintain a checklist of completed and pending tasks.

Your goal is to deliver a fully functional, locally runnable Agentic AI HR Assistant with MCP integration, dynamic tool discovery, controlled tool execution, human approval and monitoring.




13. How I recommend we actually execute this project
Since the objective is also to understand Agentic AI, MCP and LLM integration rather than simply generate code, I recommend this working approach:
Stage	What you should learn	What we should build
1	Python architecture	Project setup
2	SQLite and SQL	HR database
3	MCP fundamentals	MCP server
4	MCP client communication	Dynamic discovery
5	Ollama and Qwen	LLM integration
6	Agentic workflows	Tool selection
7	Human-in-the-loop	Leave approval
8	Streamlit	User interface
9	Pytest	Test automation
10	Observability	Execution tracing
My recommendation: Start with the MCP server before building the AI agent. First make sure the employee and leave tools work independently. Then connect the MCP client, and finally integrate Qwen 2.5.

This approach makes debugging significantly easier because you can distinguish between an MCP problem, an LLM problem and a business-logic problem.
14. First milestone – What should work?
Before proceeding to advanced features, our first milestone should demonstrate this:
Milestone 1 – Target outcome
A working local HR assistant
- [ ] Ollama successfully runs Qwen 2.5.
- [ ] MCP server starts successfully.
- [ ] MCP client connects to the server.
- [ ] Client dynamically discovers HR tools.
- [ ] Employee information tool executes successfully.
- [ ] Leave balance is retrieved from SQLite.
- [ ] AI generates a natural-language response.
- [ ] Streamlit displays the result.

Once this works, we can extend the same architecture to leave submissions, approval workflows, policy retrieval and monitoring.

One important portfolio consideration: Keep the project reproducible, include architecture diagrams, MCP tool execution screenshots, test results and a detailed README. This will make it much stronger as an Agentic AI engineering project on your GitHub and resume.