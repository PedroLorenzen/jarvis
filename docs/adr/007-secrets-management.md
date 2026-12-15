# 007 - Service-specific Secrets

**Status:** Partial — separate runtime settings; root provider fallback

## Decision
Use separate environment variables and credentials for each service.

## Reason
Limit credential exposure and enforce least privilege.

## Trade-off
Credentials must be managed and rotated separately.
