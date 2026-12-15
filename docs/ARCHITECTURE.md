# Architecture

JARVIS has two services. Core handles incoming requests and integrations; AI handles knowledge retrieval and answer generation.

```mermaid
flowchart TD
    A[Postman or Cliq] --> B[NestJS Core]
    B --> C[FastAPI]
    C --> D[Input privacy check]
    D --> E[Ollama: query embedding]
    E --> F[PostgreSQL / pgvector]
    F --> G[Outbound privacy check]
    G --> H[Anthropic]
    H --> I[Response validation]
    F -->|No matching documents| I
    I --> B
```

## Core

`apps/jarvis-core` exposes `POST /assistant` for local testing and `POST /cliq/assistant` for the Cliq integration. Both use the same token guard: `X-Jarvis-Key` must match `ZOHO_CLIQ_API_TOKEN`. Both validate the message and call AI over HTTP. Core checks the response shape and returns the answer and sources. The `/assistant` response also returns metrics. `GET /health` is public and returns only `{"status":"ok"}`.

## AI

`apps/jarvis-ai` exposes `POST /answer`. The main flow lives in `rag.py`:

1. Redact detected sensitive patterns from the question.
2. Embed the question locally and retrieve matching documents.
3. If nothing matches, return a Danish abstention without calling an LLM.
4. Sanitize the outbound question and documents in `privacy.py` before `llm.py` calls Anthropic.
5. Validate the answer and source filenames in `validation.py`.

The returned source list contains retrieved documents, not proof that each supports the answer. Timings and redaction counts are recorded without raw prompts.

## Knowledge storage

`ingest.py` reads short Markdown files and upserts one vector per file into `documents` (id, source, content, embedding). The transaction also records the embedding model and dimensions in a table comment. Deleted files are not automatically removed.

`store.py` uses parameterized SQL and exact cosine distance. Default: Nomic, 768 dimensions, top 3, minimum similarity 0.65. Similarity is not confidence. The application uses 768 dimensions for all three allowed models; native Qwen 1024 was tested only in an isolated benchmark.

To switch models, set `EMBEDDING_MODEL` and its threshold, re-ingest the complete stored corpus and restart AI. Retrieval rejects mismatched model metadata.

## Why two services?

TypeScript suits the integration layer; Python provides the AI and data tooling. The boundary keeps provider credentials and AI logic out of Core without adding queues or an agent framework.

Only PostgreSQL runs in Docker. Core, AI and Ollama run locally. Future services are listed in the [roadmap](ROADMAP.md).
