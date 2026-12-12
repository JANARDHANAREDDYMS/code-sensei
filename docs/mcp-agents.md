# MCP agent platform

The agent host uses the [official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.26.0), pinned to 1.26.0. It initializes stdio sessions, checks tool inventories, calls tools, and closes the child processes after each workflow. State survives process restarts in SQLite or DynamoDB.

## Components

- `services/agent-platform/src/codesensei_agents/agents.py`: assessment and hint workflows.
- `mcp_servers/assessment.py`: assessment context, performance summary, question search, and public question retrieval.
- `mcp_servers/hint.py`: current-question context and conditional hint persistence.
- `skills/assessment.md` and `skills/hint.md`: separate role instructions loaded into the Bedrock system prompt.
- `api.py`: authenticated HTTP host; identity is bound before spawning an MCP process.
- `store.py`: SQLite and DynamoDB adapters with version-checked writes.
- `evaluations/`: injection fixtures and a report generator with an optional live-model mode.

The skills in this package are application prompts, not Codex workspace skills.

## Run locally

From the repository root:

```bash
make install_agents
make demo_agents
make test_agents
make evaluate_agents
```

`demo_agents` runs both agents over the real MCP stdio transport with a deterministic model fixture and sample questions. `evaluate_agents` also uses that fixture by default. Neither calls an LLM or establishes prompt-injection resistance. The generated report has no safety pass rate.

For Bedrock-backed requests, export the configuration values from `services/agent-platform/.env.example` into your shell. The application reads environment variables; it does not automatically load the example file. A local configuration uses:

```bash
export CODESENSEI_STORE=sqlite
export CODESENSEI_SQLITE_PATH=.local/agents.sqlite3
export CODESENSEI_QUESTIONS_PATH="$PWD/infrastructure/lib/storage/dynamo-stack/data/questions.json"
export CODESENSEI_AUTH=local
export AWS_DEFAULT_REGION=us-east-1
export BEDROCK_MODEL_ID='<an enabled Bedrock model supporting Converse>'
make run_agents
```

The server binds to `127.0.0.1:8080`. Local authentication uses the fixed identity `local-candidate` and accepts only loopback clients. For shared environments, omit `CODESENSEI_AUTH=local` and supply `COGNITO_ISSUER` and `COGNITO_CLIENT_ID`. Requests use a verified Cognito **ID token** as `Authorization: Bearer <token>`; candidate identifiers are never accepted from public request bodies.

Create an assessment:

```bash
curl -sS http://127.0.0.1:8080/assessments \
  -H 'Content-Type: application/json' \
  -d '{"topics":["Array"],"difficulties":["easy"],"goals":"Practice reasoning about arrays"}'
```

Use the returned assessment ID to call `POST /assessments/{assessmentId}/next`, then request guidance with `POST /assessments/{assessmentId}/questions/{questionId}/hints`:

```json
{"prompt":"What should I consider first?","requestId":"2b65ce31-f231-4c65-8ad7-225e44ef1ee5"}
```

Reuse a request ID only when retrying the same prompt. New requests advance 1 → 2 → 3, then stay at 3. There is a 12-hint budget per question and a 30-question budget per assessment. A concurrent state change returns a conflict; retry against the updated context. Generation failure does not advance the tier.

`POST /assessments/{assessmentId}/questions/{questionId}/submissions` accepts `{"code":"...","language":"python","requestId":"<UUID>"}` and returns a submission ID. It persists the code and queues execution through the existing SQS distributor. A retry with the same request ID and code reuses the submission ID. Posting new code invalidates the previous execution result and any in-flight hint revision.

## Execution result ingestion

The execution service calls `POST /internal/execution-results` with `X-Execution-Key` matching `EXECUTION_INGEST_KEY`. Treat that key as a service secret, never frontend configuration. It provides:

```json
{
  "userId": "<verified candidate identity>",
  "assessmentId": "<assessment ID>",
  "questionId": "<active question>",
  "submissionId": "<latest submission ID>",
  "passed": 2,
  "total": 3,
  "executionTime": 0.02,
  "memoryKb": 1024,
  "status": "fail"
}
```

Only aggregate result fields reach the Hint Agent. Tests, expected answers, and raw stdout/stderr are excluded. Recording results also updates the candidate's cross-session topic summaries. Execution result and summary writes are separate conditional writes; retry ingestion after a partial failure. Recent submission IDs deduplicate summary updates within a rolling 100-result window.

## AWS configuration

Set `CODESENSEI_STORE=dynamodb`, `AGENT_STATE_TABLE`, `QUESTION_TABLE`, and `OPENSEARCH_LAMBDA_ARN`. The state table uses a string partition key `pk`; each item contains an integer `version` and a JSON string `document`. The CDK Dynamo stack defines `AgentStateTable`. Documents are capped at 320 KiB before writing.

The host's IAM role requires read/write access to that state table, read access to the question table, invocation permission on the OpenSearch query Lambda, and Bedrock model invocation permission. MCP child processes inherit the host's AWS credentials and a fixed candidate/session binding. The role boundary is enforced by application tool inventories and data projection; it is not an IAM sandbox separating the two subprocesses.

Build the host image from its service directory:

```bash
docker build -t codesensei-agents services/agent-platform
```

The container starts the authenticated API on port 8080. Give it AWS configuration through environment variables and an execution/task role. The React application selects the MCP-backed interface when `AGENT_API_URL` is present in its runtime configuration. Without it, the original API Gateway interface remains available. The MCP host has its own HTTP endpoints and deployment image.

## Evaluation and operational limits

```bash
.venv/bin/python evaluations/run_prompt_injection.py --live --output /tmp/live-hint-review.json
```

Live mode uses Bedrock and incurs model usage charges. Every case starts a separate question state and records the response and expected behavior for human review. The local shape guard rejects common runnable-code forms and overlong answers; it cannot prove semantic non-disclosure or detect every possible solution.

Logs record agent role, tool, outcome, request ID where applicable, tier, and elapsed time. Prompts, source code, and tokens are excluded. Hint transitions and accepted text persist together in state. Concurrency tests exercise conditional writes; they are not load benchmarks.


## React and execution integration

Set `AGENT_API_URL` in `frontend/.env`, then run `make gen_frontend_env` after building the frontend. The runtime configuration contains only the public API URL. The browser sends its Cognito ID token on every agent request. It creates assessments, selects questions, restores accepted hints, displays the backend hint level, submits code, polls results, and completes assessments through the agent API.

The MCP interface uses its own dashboard for the most recently opened assessment. It stores that assessment's identifier under the authenticated candidate in local browser storage and reloads the authoritative session from the API. It does not send new sessions through the original metrics endpoint.

Configure `EXECUTION_QUEUE_URL` and `EXECUTION_INGEST_KEY` on the agent host. Configure `AGENT_API_URL` and the same `EXECUTION_INGEST_KEY` on the existing Results Manager Lambda. The host's role needs `sqs:SendMessage` on the existing execution queue. `FRONTEND_ORIGINS` specifies the browser origins allowed by CORS. These are runtime configuration requirements; deployment resources are managed separately.

Each queued job carries a signed candidate/session/question/submission binding, language, code hash, and expiration. The executor computes the hash from the code it actually executes. The Results Manager verifies the signature and hash, then automatically posts aggregate metrics and display output to the agent API. Agent jobs bypass the legacy assessment-table writer, avoiding a mismatch between the two session formats. The Hint Agent receives only the aggregate metrics; display output stays outside its model context.

The browser polls `GET /assessments/{assessmentId}/questions/{questionId}/submissions/{submissionId}` until completion. Pending jobs block question changes and assessment completion. Result delivery is idempotent: the first accepted result is retained and duplicate callbacks do not double-count the performance summary. The distributor fails unsuccessful deliveries so SQS can retry; the executor propagates Results Manager failures instead of reporting success prematurely.
