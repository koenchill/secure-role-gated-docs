# Security Policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's
[private vulnerability reporting](https://github.com/koenchill/secure-role-gated-docs/security/advisories/new)
rather than a public issue. Include steps to reproduce and the affected version.

## Scope and known limitations

This is a demo service. Before any non-local use:

- `role` is supplied by the caller. Add real authentication and derive the role server-side.
- Redaction is pattern-based (dashed SSNs, labeled API keys); it is not a general PII detector.
- The audit log is a local append-only file with no rotation or tamper protection.
- Blocked-phrase matching is a simple substring check, not a prompt-injection defense.
- No rate limiting or request-size limits; apply them at a reverse proxy.
- Set `DISABLE_DOCS=1` to turn off Swagger UI and the OpenAPI document.
