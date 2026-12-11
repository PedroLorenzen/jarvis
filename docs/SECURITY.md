# Security

JARVIS follows security-by-design and privacy-by-design principles.

## Access Control

- Role-based access control (RBAC).
- Least privilege and default deny.
- Authenticated internal APIs.
- Independent authorization of tool requests.
- Human approval for sensitive actions.

## Secrets Management

- Environment variables for application secrets.
- Separate credentials for each service.
- Zoho credentials are restricted to Core.
- OpenAI credentials are restricted to the AI Privacy Gateway.
- Secrets must never appear in source code, logs or AI prompts.

## AI Security

- Treat AI responses and retrieved content as untrusted.
- Validate structured AI outputs.
- Restrict tools through an explicit allowlist.
- Prevent unauthorized tool execution.
- Route external LLM requests through the Privacy Gateway.
- Block requests when security or privacy validation fails.

## Data Protection

- Local-first data processing.
- Data minimization and field allowlisting.
- Sensitive data detection and pseudonymization.
- Permission-aware knowledge retrieval.
- Encryption in transit and at rest.
- No sensitive data in logs.

## Infrastructure Security

- Network isolation.
- Restricted service and database access.
- Non-root containers.
- Regular security updates.
- Rate limiting and audit logging.

## DevSecOps

| Tool | Purpose |
| --- | --- |
| Dependabot | Dependency monitoring |
| GitHub Secret Protection | Secret detection |
| Gitleaks | Secret scanning |
| CodeQL | Static code analysis |
| Bandit | Python security analysis |
| npm audit | Node.js dependency scanning |
| pip-audit | Python dependency scanning |
| Trivy | Container and dependency scanning |
| GitHub Actions | Automated security checks |
| n8n | Security monitoring and notifications |

## Development Rules

- Use synthetic data during initial development.
- Review security-sensitive changes before merging.
- Do not connect production systems until required security controls are implemented and tested.

## Database Security

- Enable and force RLS on access-controlled tables.
- Use default-deny policies.
- Separate application and migration roles.
- Application roles must not own tables or bypass RLS.
- Use trusted, transaction-scoped authorization context.
- Test data isolation between users and organizations.
