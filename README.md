# Code Sensei

Code Sensei is an agentic AI-powered technical interview platform with two specialized LLM agents: an Assessment Agent and a Hint Agent. The design uses stateless agents with session state externalized to DynamoDB and Redis.

## Core capabilities

### Assessment and session state

The Assessment Agent handles technical assessments, while the Hint Agent provides task-focused guidance. Session state is persisted outside the agents rather than retained as agent-local state.

### Progressive hints

Per-question hint tracking constrains guidance across three levels, from conceptual nudges toward pseudocode. Controlled context retrieval supports focused hints while minimizing prompt token usage.

| Level | Intended guidance |
| --- | --- |
| 1 | Conceptual nudge |
| 2 | More specific reasoning direction |
| 3 | Pseudocode-oriented guidance |

This describes intended behavior, not a guarantee that every model response avoids solution disclosure.

### Isolated code execution

Code submissions run in isolated ECS Fargate environments with CPU and memory caps. The project summary does not claim additional network restrictions, a particular language-container design, or comprehensive sandbox security certification.

### Adversarial agent testing

Prompt-injection testing included role bypass and session manipulation. Testing and response refinement focused on guiding candidates toward reasoning rather than revealing solutions. Agent-behavior testing is distinct from proving execution-environment security.

## Architecture

```mermaid
flowchart TB
    candidate[Candidate] --> platform[Interview platform]
    platform --> assessment[Assessment Agent]
    platform --> hint[Hint Agent]
    assessment <--> state[(External session state<br/>DynamoDB / Redis)]
    hint <--> state
    context[Controlled context retrieval] --> hint
    tiers[Per-question hint tracking<br/>Conceptual nudge → pseudocode] --> hint
    platform --> execution[ECS Fargate execution<br/>CPU and memory caps]
    attacks[Adversarial agent testing<br/>Role bypass / session manipulation] -.-> hint
```

The diagram summarizes responsibilities. It does not establish a measured concurrent-user capacity, deployment topology, or exhaustive execution and authorization behavior.

## Technology summary

Go, TypeScript, React, AWS EKS, ECS, DynamoDB, LangGraph, and PyTorch. DynamoDB and Redis describe the external session-state architecture; individual local adapters and optional integrations depend on repository configuration.

## Local agent demo

The repository provides a local agent package and Make targets. With Python 3.11 or newer, run from the repository root:

```sh
make install_agents
make demo_agents
```

The demo uses an offline model fixture and SQLite for local development; it is not a demonstration of production DynamoDB/Redis throughput or live model quality.

To run the local checks and fixture evaluation:

```sh
make test_agents
make evaluate_agents
```

These commands are developer checks, not evidence of a particular live security or performance result. No tests or live model evaluations were run for this documentation update.

The agent configuration example is at `services/agent-platform/.env.example`. After configuring the necessary services and credentials, the HTTP host can be started with:

```sh
make run_agents
```

Frontend and infrastructure Make targets are provided in `Makefile`. Review configuration and cloud costs before running deployment commands. Source files and demo assets may cover implementation details beyond this résumé-scoped overview; their presence does not establish additional deployment, capacity, or security claims here.

## Repository layout

- `services/agent-platform/`: agent workflows and local host.
- `frontend/`: React application.
- `infrastructure/`: AWS infrastructure definitions and application services.
- `tests/agents/`: local agent checks.
- `evaluations/`: prompt-injection evaluation tooling.

## Contributors

- Aaron Bengochea
- Timothy Cao
- Janardhan Reddy
- Allan Thekkepeedika
