# Architecture

JARVIS is an AI assistant that combines AI reasoning, system integrations,
knowledge retrieval and automation.

## System Overview

```mermaid
flowchart TD
    Cliq[Zoho Cliq] <--> Core[JARVIS Core - NestJS]
    CRM[Zoho CRM] <--> Core
    Desk[Zoho Desk] <--> Core
    N8N[n8n] <--> Core
    Core <--> AI[JARVIS AI - Python]
    Core <--> Redis[(Redis)]
    AI <--> Redis
    AI <--> DB[(PostgreSQL / pgvector)]
    AI <--> Ollama[Local Embeddings]
    AI <--> Privacy[Privacy Gateway]
    Privacy <--> OpenAI[OpenAI API]
```

## Applications

### JARVIS Core

- System integrations
- Authentication and authorization
- Tool execution
- Event handling and scheduling
- Human approvals

### JARVIS AI

- AI orchestration
- Knowledge retrieval (RAG)
- Memory management
- Data processing
- Privacy enforcement

## Operating Modes

- Interactive: Responds to user requests.
- Reactive: Responds to system events.
- Proactive: Performs scheduled tasks and analysis.

## Design Principles

- Deterministic code controls system behavior.
- AI provides reasoning and recommendations.
- Data is processed locally whenever possible.
- External AI receives only explicitly permitted data.
- Sensitive actions require human approval.
- Services have clearly defined responsibilities.

## Communication

Services communicate through authenticated REST APIs.
Background jobs are handled through Redis and BullMQ.

## Infrastructure

- Docker Compose for local development.
- Coolify for deployment.
- GitHub Actions for CI/CD and security checks.
- n8n for operational automation.

## Technology Stack

| Technology | Purpose |
| --- | --- |
| TypeScript | Core application language |
| NestJS | Core application framework |
| Python | AI application language |
| FastAPI | AI service API |
| Pydantic | Data validation |
| OpenAI API | AI reasoning |
| Ollama | Local embedding generation |
| PostgreSQL | Persistent storage |
| pgvector | Vector storage and similarity search |
| Redis | Caching, queues and short-term memory |
| BullMQ | Background job processing |
| Microsoft Presidio | Sensitive data detection |
| n8n | Workflow automation |
| Docker Compose | Local infrastructure |
| Coolify | Deployment |
| GitHub Actions | CI/CD |
| Jest | Core application testing |
| Pytest | AI application testing |
| Postman | API testing |

## Service Boundaries

### Core

- Owns external system integrations and credentials.
- Authorizes and executes business actions.
- Manages events, background jobs and approvals.
- Does not communicate directly with external LLMs.

### AI

- Owns AI orchestration, RAG and memory.
- Proposes actions through structured tool requests.
- Routes external LLM requests through the Privacy Gateway.
- Does not access Zoho APIs or execute business actions directly.

### Shared Rules

- Services authenticate all internal API requests.
- Each service owns its credentials and data access.
- AI-generated actions are never implicitly trusted.
- Authorization and privacy rules are enforced by code.
- Unauthorized actions are denied by default.

## Data Flow

1. Core authenticates the user or incoming event.
2. AI determines the required information or tools.
3. Core authorizes and executes tool requests.
4. AI processes retrieved data locally.
5. The Privacy Gateway validates any external LLM request.
6. AI validates the response and resolves local references.
7. Core delivers the authorized result.

External LLM requests are optional.

## Trust Boundaries

- External requests require authentication and authorization.
- Internal services authenticate each other.
- Tool requests require independent authorization.
- Data retrieval respects user permissions.
- External LLM requests require privacy validation.
- Sensitive actions require human approval.
- Retrieved content and AI responses are treated as untrusted input.
- Failed security or privacy checks block the operation.
