# JARVIS

A privacy-first AI assistant combining intelligent orchestration, system integrations, knowledge retrieval, persistent memory and event-driven automation.

JARVIS is designed to understand business context, retrieve relevant knowledge, propose actions and automate complex workflows while maintaining strict control over data and permissions.

## Project Status

Early development. The architecture and security requirements are defined, with implementation in progress.

## Planned Capabilities

- Custom AI orchestration and tool execution
- Local-first Retrieval-Augmented Generation (RAG)
- Short-term and persistent memory
- Context-aware support draft generation
- Zoho CRM, Desk and Cliq integrations
- Event-driven and scheduled automation
- Proactive analysis and recommendations
- Human-in-the-loop approval workflows

## Architecture

```mermaid
flowchart LR
    Cliq[Zoho Cliq] <--> Core[JARVIS Core]
    CRM[Zoho CRM] <--> Core
    Desk[Zoho Desk] <--> Core
    N8N[n8n] <--> Core
    Core <--> AI[JARVIS AI]
    Core <--> Redis
    AI <--> Redis
    AI <--> DB[PostgreSQL / pgvector]
    AI <--> Ollama[Local Embeddings]
    AI <--> Gateway[Privacy Gateway]
    Gateway <--> OpenAI[OpenAI API]
```

## Technology Stack

| Area | Technologies |
| --- | --- |
| Backend | TypeScript, NestJS |
| AI | Python, FastAPI, Pydantic, OpenAI |
| Knowledge Retrieval | PostgreSQL, pgvector, Ollama |
| Memory and Queues | PostgreSQL, Redis, BullMQ |
| Privacy | Microsoft Presidio, Custom Privacy Gateway |
| Automation | n8n |
| Infrastructure | Docker Compose, Coolify |
| Testing | Jest, Pytest, Postman |
| CI/CD | GitHub Actions |

## Security by Design

- Role-Based Access Control (RBAC)
- Granular permissions
- PostgreSQL Row-Level Security (RLS)
- Least privilege and default deny
- User and tenant isolation
- Permission-aware knowledge retrieval
- Data minimization and pseudonymization
- Deterministic authorization and tool execution
- Human approval for sensitive actions

## Operating Modes

| Mode | Purpose |
| --- | --- |
| Interactive | Respond to user requests |
| Reactive | Respond to system events |
| Proactive | Perform scheduled analysis and automation |

## Repository Structure

```text
jarvis/
├── apps/
│   ├── jarvis-core/     # Integrations and business logic
│   └── jarvis-ai/       # AI orchestration, RAG and memory
├── docs/               # Project documentation
├── infrastructure/     # Infrastructure configuration
└── .github/            # CI/CD and repository automation
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Security](docs/SECURITY.md)
- [Data Policy](docs/DATA_POLICY.md)
- [Architecture Decisions](docs/adr/README.md)
- [Development Roadmap](docs/ROADMAP.md)

## License

MIT
