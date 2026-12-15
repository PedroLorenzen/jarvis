# Security

The PoC is designed for local synthetic data, not customer information.

## Implemented controls

- Core and AI validate request bodies; Core limits messages to 2,000 characters.
- Core's `/assistant` and `/cliq/assistant` share the existing guard: `X-Jarvis-Key` must match the 64-character hexadecimal `ZOHO_CLIQ_API_TOKEN`, checked with a timing-safe comparison. Missing or incorrect credentials return 401; missing or malformed server token configuration returns 503 before processing. The internal AI API has no authentication.
- `/health` stays public and returns only `{"status":"ok"}`. It reports liveness without configuration, credentials or downstream service details.
- Core and PostgreSQL bind to loopback; the documented AI startup does the same. Keep Ollama local.
- One LLM entry point checks the outbound payload before accessing Anthropic. Recognizer or policy failures block the call.
- Responses are checked for length, supported sensitive patterns and unknown Markdown source names. Core validates returned metrics.
- Application metrics omit raw questions, answers and credentials. Handled upstream errors return generic messages.
- One ignored root `.env` stores local configuration. Each loader imports only its service's allowed keys. This limits accidental credential propagation, not filesystem access by local processes.
- No automatic provider failover or retries. Core waits up to 75 seconds locally or 35 for Cliq; Ollama and provider requests use 30-second HTTP timeouts. Database connection and statement limits are 5 seconds.

## Privacy checks

Presidio pattern recognizers cover CPR-like numbers, email, phone, card and address shapes. The outbound guard scans keys and values, rescans serialized content and limits its length. It is not a full data-classification or anonymization system.

All 50 annotated regression cases passed at the mocked provider transport. See [evaluation](EVALUATION.md) for what that does and does not establish.

## Repository security

The existing local hooks use Gitleaks and Trivy. Pre-commit scans staged secrets and the full index snapshot; pre-push scans history and pushed commit tips for secrets, and tip snapshots for vulnerabilities/misconfigurations. HIGH/CRITICAL findings block. Lower severities are reported. Missing tools and scanner failures block under the documented policy.

See [hook tests](../.githooks/tests/README.md) for exact behavior, prerequisites and exceptions. Hook implementation was not included in this documentation review archive.

## Not implemented

User identity, RBAC, RLS, internal service authentication, replay protection, rate limiting, production audit controls and deployment hardening. Prompt instructions and pattern checks cannot guarantee factuality or prevent every disclosure. Do not expose the local assistant route publicly.
