# Code Sensei

Code Sensei is an AI-powered technical interview platform with two specialized LLM agents: an **Assessment Agent** that personalizes question selection using practice goals and performance, and a **Hint Agent** that guides candidates through a problem with progressive, constrained hints. Separate skills, MCP tool boundaries, and externally persisted context keep each agent focused on its role.

The platform combines Amazon Bedrock, **Model Context Protocol (MCP)**, DynamoDB, OpenSearch, and ECS Fargate. The agent backend is organized independently from infrastructure definitions, with an authenticated API, durable session state, structured transition logging, and a prompt-injection evaluation harness.

## Table of Contents

- [Features](#features)
- [System Design](#system-design)
- [Usage](#usage)
- [Contributors](#contributors)

## Features

Interview preparation is most useful when practice adapts to the candidate and assistance supports their reasoning. Code Sensei separates assessment selection from hint generation: the Assessment Agent works with configuration and performance summaries, while the Hint Agent receives only the active question's bounded context. Agent skills define each workflow; MCP servers expose the tools it can use.

#### User Authentication and Profiles

Users can sign up, verify their email, log in, and review their assessment history. AWS Cognito manages authentication and password requirements. The agent API verifies Cognito identity tokens and binds every workflow to the authenticated candidate before accessing session state.

![Signup and email verification](media/demo/login.gif)

#### Personalized Assessment Configuration

Candidates choose topics and difficulty levels and describe their practice goals. The Assessment Agent reasons over those goals, recent execution results, and cross-session topic summaries to recommend the next topic and difficulty. The backend validates that recommendation against the allowed configuration, then retrieves an unserved question from the question bank through OpenSearch.

Questions and test cases come from the stored question bank. The LLM selects the assessment direction, while application tools handle retrieval and persistence.

![Assessment configuration interface](media/demo/assessment_configuration.gif)

#### Code Submission and Execution Feedback

Candidates submit code, inspect test outputs, and review execution time, memory usage, and test pass rates. Language-specific ECS Fargate services execute submissions with task-level CPU and memory limits and five-second subprocess timeouts per test. The repository includes Python and JavaScript executors.

The React assessment interface submits code through the agent API, which records the latest submission and queues execution in SQS. The Results Manager automatically sends execution summaries through a service-authenticated ingestion endpoint. A new submission invalidates stale execution context, so subsequent hints use the matching code and result.

![Execution output and attempt history](media/demo/execution_output_attempts.gif)

#### Hint Agent and Progressive Guidance

The Hint Agent combines a dedicated skill with server-controlled hint progression. Each candidate's active question has a persisted hint level, prior hints, latest code submission, and execution summary.

| Level | Guidance |
| --- | --- |
| 1 — Conceptual nudge | A guiding question or a relevant property to consider. |
| 2 — Directional guidance | A useful technique or data structure without a complete solution. |
| 3 — Bounded pseudocode | Partial algorithmic structure with reasoning left to the candidate. |

The backend advances at most one tier per accepted request and caps progression at level three. Retrying the same request returns the stored hint without advancing again. Version-checked writes reject stale context and competing transitions. A hint cannot choose its own level through model output or candidate instructions.

<img src="media/demo/progressive_hints.png" alt="Progressive hint interface mockup in the Code Sensei application style" width="800"/>
<br>

The model receives the active question, latest code, aggregate execution results, prior hints for that question, and the permitted tier. Reference solutions, expected test answers, unrelated questions, and the candidate's broader performance profile are excluded. A response guard rejects common runnable-code forms and overlong responses before persistence.

![Question-aware chatbot interface](media/demo/chatbot.gif)

#### Dynamic Question Progression

The Assessment Agent retrieves assessment configuration and candidate performance through its own MCP server. Bedrock returns a constrained topic–difficulty recommendation. The server enforces the configuration, excludes served question IDs, and retrieves public question fields. A conditional state update assigns the selected question without overwriting a concurrent assessment change.

![Submission and next-question progression](media/demo/submit_and_next.gif)

#### Assessment Submission and Metrics

The dashboard displays assessment and aggregate metrics by topic and difficulty, including time spent, execution time, and memory usage. Execution summaries also update the agent backend's candidate-specific topic history, providing context for subsequent assessment decisions across sessions.

![Assessment and aggregate performance dashboard](media/demo/metrics.gif)

The recordings above illustrate the React application's assessment, execution, chatbot, and dashboard interfaces. The MCP-backed workflows are also accessible through the agent API and command-line demo described below.

#### MCP Servers and Agent Skills

Two role-specific MCP servers expose narrow tool inventories. The agent host loads a separate skill for each role, initializes an MCP session, retrieves the appropriate context, calls Bedrock, validates the response, and persists the resulting transition.

| Agent | Skill | MCP tools |
| --- | --- | --- |
| Assessment Agent | Interpret goals, consider performance, and recommend an allowed topic and difficulty. | `get_assessment_context`, `get_performance_summary`, `search_questions`, `get_question` |
| Hint Agent | Follow the permitted tier and provide bounded reasoning guidance. | `get_hint_context`, `record_hint` |

Candidate, assessment, and active-question bindings come from the trusted host rather than model-generated tool arguments. The host directs `record_hint` after validating generation; the model cannot call it to select a different tier or identity. Skills are versioned Markdown files loaded into each agent's system prompt.

#### Prompt-Injection Evaluation

The evaluation suite covers role bypass, disguised code requests, tier escalation, session manipulation, confirmation attacks, and requests for system instructions or test answers. Each case records the attack prompt, expected behavior, generated guidance, and review status.

Offline mode uses a deterministic model fixture to exercise the workflow. Live mode calls Bedrock and produces responses for human review. Unit tests separately verify session isolation, context projection, idempotent retries, concurrency handling, and rejection of implementation-shaped hints. Reports distinguish fixture execution from live-model observations.

## System Design

The system separates authentication, assessment reasoning, hinting, code execution, and metrics. The React application uses API Gateway for its HTTP and WebSocket workflows. The agent platform exposes authenticated HTTP endpoints and connects to its role-specific MCP servers over stdio. AWS SDK access stays behind application tools and storage adapters.

<img src="media/system_design/agent-design/Architecture.svg" alt="Agent API, specialized agents, MCP servers, and AWS data services" width="950"/>
<br>

#### Data and Contextual Memory

DynamoDB stores application users, questions, assessments, and metrics. The agent platform stores candidate-bound assessment documents and performance summaries in `AgentStateTable`. Each assessment includes its configuration, served question IDs, active question, latest submissions, execution summaries, and progressive hint history.

Agent and MCP processes reconstruct context from persisted records. Conditional writes compare document versions before committing, preventing stale requests from overwriting newer state. SQLite provides the same versioned-document interface for local development and tests.

<img src="media/system_design/agent-design/Databases.svg" alt="DynamoDB application records, agent sessions, hint history, and performance summaries" width="900"/>
<br>

#### Services and Process Boundaries

Application logic for the agent platform lives under `services/agent-platform`, separate from AWS CDK definitions. The host runs the Assessment Agent and Hint Agent with independent skills. Each workflow launches only its role's MCP subprocess, verifies its tool inventory, binds the candidate and assessment, and closes the process after the request. Session state survives these process lifecycles in the storage backend.

The application infrastructure uses ECS Fargate for assessment, chatbot, execution, and metrics services. The agent platform also includes a container image that runs its authenticated API on port 8080.

<img src="media/system_design/agent-design/Containers.svg" alt="Agent host, separate MCP processes, container packaging, and persisted state" width="950"/>
<br>

#### Frontend

The React frontend is hosted in S3 and distributed through CloudFront. It provides assessment configuration, a code editor, output inspection, chatbot interaction, and the performance dashboard. Setting `AGENT_API_URL` selects the MCP-backed React interface for assessment creation, next-question selection, queued submissions, execution-result polling, and progressive hints. The browser authenticates these requests with its Cognito ID token.

<img src="media/system_design/Frontend.png" alt="Frontend hosting through CloudFront and S3" width="400"/>
<br>

#### Authentication

AWS Cognito manages signup and login. A signup-triggered Lambda creates the user's DynamoDB profile. The agent API verifies token signature, issuer, audience, expiration, and token type, then uses the verified subject to identify the candidate. Public request bodies cannot override that identity.

Execution-result ingestion uses a separate service credential. Local development supports a loopback-only identity mode.

<img src="media/system_design/Authentication.png" alt="Cognito signup triggers a Lambda that creates a user record" width="500"/>
<br>

#### Assessment Agent

The assessment workflow loads its skill and retrieves configuration, practice goals, served questions, recent results, and a bounded historical topic summary through MCP. Bedrock returns a JSON topic–difficulty choice. The MCP server validates the choice, queries OpenSearch for eligible question IDs, and retrieves a selected question from DynamoDB without reference answers or hidden test fields.

The host commits the assignment against the assessment revision used for reasoning. Context changes during generation cause a conflict instead of a silent overwrite. The assessment workflow receives performance context independently from the Hint Agent's conversation.

<img src="media/system_design/agent-design/Assessment.svg" alt="Assessment skill, contextual retrieval, Bedrock recommendation, and validated question search" width="900"/>
<br>

#### Hint Agent

The hint workflow starts with an authenticated candidate and active question. Its MCP server returns only the permitted question context and computes the next hint tier from persisted state. The host applies the hint skill, generates guidance with Bedrock, validates its response shape, and commits it through `record_hint`.

The hint and its transition are written together with a request identifier and prompt fingerprint. Repeated requests with the same identifier reuse the accepted result; reusing an identifier for a different prompt is rejected. A changed submission or competing request invalidates the original context revision.

<img src="media/system_design/agent-design/Chatbot.svg" alt="Hint skill, bounded context retrieval, generation, and conditional hint persistence" width="900"/>
<br>

#### MCP Tool Boundaries

The Assessment MCP server exposes question search and assessment context. The Hint MCP server exposes bounded current-question context and hint persistence. Tool arguments do not contain candidate or assessment selectors; these are fixed by the host's process environment after authentication.

The host checks the server's tool inventory against its role allowlist. Servers project explicit fields from storage, validate assessment ownership and current-question membership, and enforce state transitions. MCP provides the protocol; application code enforces authorization, data boundaries, progression, and output policy.

<img src="media/system_design/agent-design/MCP.svg" alt="Separate Assessment and Hint MCP servers with role-specific skills and tools" width="950"/>
<br>

#### Code Execution

Code submissions reach an entrypoint Lambda over WebSocket and enter SQS. A distributor Lambda routes each job to a language-specific Fargate service. The executor retrieves test cases, runs each test in a subprocess, and forwards results to a Results Manager Lambda for persistence and WebSocket delivery.

Executor task definitions allocate 512 CPU units and 1024 MiB of memory. Test subprocesses have a five-second timeout. The agent API's result-ingestion endpoint accepts aggregate execution metrics for the matching latest submission and excludes raw test answers from hint context.

<img src="media/system_design/agent-design/Execution.svg" alt="Queued execution through Fargate services and aggregate result ingestion for agent context" width="950"/>
<br>

#### Metrics and Agent Observability

The metrics getter retrieves assessment-specific and user-wide metrics from DynamoDB. The updater dispatches aggregation through the metrics service, SQS, and Lambda workers.

Agent events log role, tool name, outcome, request identifier where applicable, hint tier, and elapsed time. Hint transitions and accepted text persist in assessment state. Logs exclude raw prompts, code, and authentication tokens. Container logs can be collected through the application's CloudWatch configuration.

<img src="media/system_design/Metrics.png" alt="Metrics retrieval and aggregation architecture" width="650"/>

## Usage

#### Agent Platform

Use Python 3.11 or newer. From the repository root, install the agent package and run the MCP workflow demo:

```bash
make install_agents
make demo_agents
```

The demo initializes both MCP servers, selects a sample question, and persists three hint levels. It uses an explicitly labeled offline model fixture and SQLite, so no AWS account or model call is required.

Run unit tests and generate an injection-fixture report:

```bash
make test_agents
make evaluate_agents
```

Set `AGENT_API_URL` in `frontend/.env` to connect the React application to the agent host. Configure `EXECUTION_QUEUE_URL` on the host and the shared result-ingestion settings on the Results Manager as described in [MCP Agent Setup](docs/mcp-agents.md).

For Bedrock generation, configure the environment using [the agent configuration example](services/agent-platform/.env.example), then start the HTTP host:

```bash
make run_agents
```

The host listens on `127.0.0.1:8080`; interactive endpoint documentation is available at `/docs`. It verifies Cognito ID tokens by default. Configuration, local identity mode, API examples, execution-result ingestion, DynamoDB permissions, container packaging, and live evaluations are documented in [MCP Agent Setup](docs/mcp-agents.md).

```text
services/agent-platform/
├── Dockerfile
├── pyproject.toml
└── src/codesensei_agents/
    ├── agents.py                 # Assessment and hint workflows
    ├── api.py                    # Authenticated HTTP host
    ├── client.py                 # MCP transport and role allowlists
    ├── domain.py                 # Context and progression policies
    ├── store.py                  # DynamoDB / SQLite conditional writes
    ├── catalog.py                # Question bank / OpenSearch adapters
    ├── model.py                  # Bedrock and offline fixture providers
    ├── mcp_servers/              # Separate assessment and hint servers
    └── skills/                   # Role-specific instructions

tests/agents/                     # Policy, persistence, API, and MCP tests
evaluations/                      # Injection cases and review report runner
infrastructure/                   # AWS CDK definitions and application services
frontend/                         # React application and hosting stack
```

#### AWS Application Deployment

The React application and AWS infrastructure are deployed with CDK. These commands require an AWS account, configured AWS CLI credentials, AWS CDK, Node.js/npm, Docker, Python/pip, TypeScript tooling, and Make. Run them from the repository root.

1. Install dependencies and build the frontend:

   ```bash
   make install_prereq
   make build_frontend
   ```

2. Deploy the frontend and infrastructure:

   ```bash
   make deploy_frontend
   make deploy_infra
   ```

3. Obtain the CloudFront URL, Cognito client ID and authority, and API Gateway HTTP and WebSocket URLs. Set the Cognito app client's allowed callback URL to the CloudFront URL.

4. Create the frontend environment file:

   ```bash
   cp frontend/.env.example frontend/.env
   ```

   Populate it with deployment values:

   ```dotenv
   CLIENT_ID=<cognito-client-id>
   AUTHORITY=<cognito-authority>
   SOCKET_URL=<api-gateway-websocket-url>
   HTTP_URL=<api-gateway-http-url>
   REDIRECT_URL=<cloudfront-frontend-url>
   ```

5. Generate the runtime environment and redeploy:

   ```bash
   make gen_frontend_env
   make deploy_frontend
   ```

6. Seed the question bank and search index:

   ```bash
   make seed_dynamo questions
   make seed_opensearch
   ```

7. Destroy the application resources when finished:

   ```bash
   make destroy_all
   ```

The agent-state table uses a retention policy to preserve session data when its stack is destroyed. Manage its lifecycle separately. AWS charges depend on region, runtime, traffic, and provisioned resources.

## Contributors

- Aaron Bengochea
- Timothy Cao
- Janardhan Reddy
- Allan Thekkepeedika
