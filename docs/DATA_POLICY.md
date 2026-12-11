# Data Policy

JARVIS processes data locally whenever possible.

## Data Classification

| Classification | External LLM Access |
| --- | --- |
| Public | Allowed after validation |
| Internal | Explicit approval required |
| Confidential | Approved and minimized representations only |
| Restricted | Prohibited |
| Unclassified | Denied by default |

## Data Access

- Respect user and service permissions.
- Preserve source-system access permissions.
- Retrieve only necessary information.
- Use explicit field allowlists.
- Never grant AI direct access to business systems.

## Data Isolation

- Enforce PostgreSQL Row-Level Security (RLS).
- Isolate user and organization data.
- Apply access controls to documents, chunks and embeddings.
- Isolate conversation history and persistent memory.
- Enforce access controls on Redis data.
- Deny access when authorization context is missing.
- Invalidate access when source permissions change.

## External AI

- All requests pass through the Privacy Gateway.
- Remove unnecessary and identifying information.
- Block credentials and restricted data.
- Never send raw CRM records, tickets or attachments.
- Sensitive data detection alone cannot authorize disclosure.
- Block requests when privacy validation fails.

## Knowledge and Memory

- Generate embeddings locally.
- Apply access controls to knowledge retrieval.
- Store only necessary information.
- Enforce data retention and deletion policies.
- Resolve pseudonymized references locally.
- Validate permissions before restoring local references.

## Logging

- Never log credentials or sensitive payloads.
- Record security events and authorization decisions.
- Restrict access to audit logs.

## Development

- Use synthetic data until security controls are verified.
- Never commit customer data to the repository.
- Production data requires explicit authorization.
