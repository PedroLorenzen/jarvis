# Data policy

## Current PoC

Use fictional documents and questions only. Never ingest customer records, real personal information, credentials or confidential business data.

Embeddings and retrieval run locally. Anthropic receives the sanitized question and retrieved document content, not the entire database. Pattern recognition can miss sensitive information; passing the guard is not authorization to disclose it.

Keep secrets in private environment files. Do not commit them or include them in prompts, reports or screenshots. Sanitization does not guarantee zero retention; provider terms must be reviewed before real data use.

## Before real data

| Classification | Intended external access policy |
| --- | --- |
| Public | After validation |
| Internal | Explicit approval |
| Confidential | Approved, minimized representation only |
| Restricted or unclassified | Denied |

These are future policy requirements, not implemented enforcement. Add permission-aware retrieval, tenant isolation, retention/deletion rules and explicit authorization before using real data.
