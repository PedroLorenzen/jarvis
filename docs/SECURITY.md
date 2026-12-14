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

### Local Git Hooks

- Pre-commit scans staged secrets with Gitleaks and the complete active index
  snapshot with Trivy, including when `GIT_INDEX_FILE` is set.
- Pre-push scans Gitleaks history using `--all` plus each explicitly pushed
  commit tip, including history unreachable from local refs. Trivy scans each
  unique tip. Commit-referencing tags are peeled; deletions have no snapshot.
  Intermediate commits receive secret scanning only.
- Trivy scans vulnerabilities and misconfigurations, including development
  dependencies. UNKNOWN, LOW and MEDIUM are reported; HIGH and CRITICAL block.
  The temporarily accepted LOW finding in `minimatch@11.0.9` remains visible.
- Git, Gitleaks, Trivy and Node.js (already required by Core) must be available
  on PATH. Missing tools, scanner failures, invalid reports and unknown or
  coverage-related Trivy warnings block. Only the exact pip license-metadata
  and notification-request warnings documented in the tests are report-only.
  Nonzero scanner exit codes are preserved; hook policy failures return 1.
- JSON validation checks report structure, not analyzer coverage. Trivy may
  legitimately omit `Results` when no supported targets produce results.
- Snapshots use temporary indexes and `checkout-index`; neither the original
  index nor working tree is modified. File hashes must match the Git blobs.
  Working-tree Trivy configuration and ignore files are not loaded.
- Sparse files are included. Symlinks, submodules, unresolved index entries,
  checkout filters, `ident` and working-tree encodings are unsupported and block.
  Any newline conversion that changes blob bytes also blocks. The current
  repository does not require these content transformations.
- Temporary files are removed on exit, HUP, INT and TERM. SIGKILL, power loss
  and filesystem cleanup failures can leave temporary files requiring removal.

See [hook tests and validation](../.githooks/tests/README.md) for reproduction.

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
