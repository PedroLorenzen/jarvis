# Roadmap

## Current

Local RAG with NestJS, FastAPI, PostgreSQL/pgvector, Ollama, Anthropic, pattern-based privacy checks and Danish evaluation. Cliq route is locally tested.

## Next

- Review runtime code and commit the PoC in logical changes.
- Verify external Cliq delivery through an approved HTTPS route.
- Review retrieval gaps and answer evaluation failures.
- Add independent CI and verify security hooks across supported environments.

## Before production

Add user and service authentication, granular authorization, RLS, data classification, retention/deletion, stronger privacy enforcement, audit controls and deployment hardening.

## Later, when needed

Zoho CRM/Desk tools with deterministic authorization and human approval; memory; hybrid retrieval; Redis/BullMQ; n8n automation; Coolify deployment and monitoring.

These are planned capabilities, not current features.
