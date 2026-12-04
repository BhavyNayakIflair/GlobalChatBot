# Security Policy & Architecture

## Implemented Controls
- **Authentication & Sessions**: Argon2 password hashing (`pwdlib`), password policy enforcement, short-lived JWT access tokens (15m) + rotating `HttpOnly`, `Secure`, `SameSite=Lax` refresh cookies with family-based reuse detection, double-submit CSRF tokens (`X-CSRF-Token`), Redis-backed login throttling/lockout, single-use hashed tokens for email verification and password reset, and invite-only default registration in production.
- **Authorization & Isolation**: Multi-tenant query scoping on every admin route plus `require_role` RBAC (`owner`, `admin`, `member`).
- **Widget Security**: Short-lived widget JWT tokens, per-chatbot domain allow-lists (deny-empty outside development), optional Cloudflare Turnstile verification with hostname check, trusted-proxy-aware IP extraction (`TRUSTED_PROXY_IPS`), and rate limiting.
- **Outbound SSRF Protection**: `app/core/safe_http.py` enforces HTTPS on port 443 and public DNS resolution with IP pinning and redirect validation; self-hosted targets require explicit `OUTBOUND_ALLOWED_HOSTS` opt-in; cloud metadata ranges (`169.254.0.0/16`, `fe80::/10`, `metadata.google.internal`) are always blocked.
- **Secrets at Rest**: Integration secrets (`secret`, `auth_token`, `smtp_password`, `headers`) are encrypted with Fernet (`INTEGRATION_ENCRYPTION_KEY` / `MultiFernet` rotation) and never copied into background job payloads.
- **AI Safety**: Retrieved knowledge is wrapped in `<<<UNTRUSTED_KNOWLEDGE>>>` blocks with control-token neutralization, tool arguments are schema-validated, side-effect tools support extra-turn confirmation, per-conversation tool-call caps apply, and PII is redacted from structured logs and Sentry events.

## Reporting Vulnerabilities
Please report security issues privately to the repository maintainers rather than opening a public issue.
