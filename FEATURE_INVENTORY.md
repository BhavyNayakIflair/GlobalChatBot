# Feature Inventory

## Existing routes and screens
| Area | Route/page | Existing behavior/API calls/actions | Redesign status |
|---|---|---|---|
| Authentication | `/login` | Email/password login via `authApi.login`; redirect when authenticated; 401 handling stays in API client | PASS |
| Authentication | `/register` | Company, name, email, password via `authApi.register`; redirect after success | PASS |
| Dashboard | `/` | `conversationApi.stats`, `conversationApi.list`, `chatbotApi.options`; create chatbot link | PASS |
| Chatbot list | `/chatbots` | `chatbotApi.list`; open settings; create chatbot | PASS |
| Create chatbot | `/chatbots/new` | Name, welcome message, allowed domain via `chatbotApi.create`; redirects to knowledge tab | PASS |
| Chatbot settings | `/chatbots/:id` | `chatbotApi.get/update/remove/rotateKey/embed`; General/Appearance/Knowledge/Integrations/Install tabs | PASS |
| Playground | `/chatbots/:id/playground` | Public chat SSE, source citations & tool events, widget-token flow | PASS |
| Knowledge | Settings Knowledge tab | `knowledgeApi.list/get/addText/addUrl/addFile/remove` + async `jobsApi` PDF/DOCX/crawl/re-sync progress | PASS |
| Conversations list | `/conversations` | `conversationApi.list` (paginated, status/chatbot filter), Unanswered tab, CSV export | PASS |
| Conversation detail | `/conversations/:id` | `conversationApi.get`, human takeover (`pause/resume`, status, assign), live dashboard reply | PASS |
| Leads | `/leads` | `conversationApi.leads`, `exportLeads`, chatbot filter; open linked conversation | PASS |
| Integrations | Settings Integrations tab | `integrationApi.types/list/create/update/remove/test`, CRM presets, webhook event selection, masked encrypted secrets | PASS |
| Settings | `/settings` | Profile, Change Password, Team RBAC/Invites, Audit Log, GDPR export/purge & retention | PASS |
| 404/error | unmatched route | Designed 404 state renders for unmatched routes | PASS |

## Shared UI and shell
- Desktop/mobile app shell, left navigation, tenant/user footer, logout.
- Theme toggle with persisted `gcb_theme` key, default system; cookie-backed `HttpOnly` refresh + double-submit CSRF interceptor (`withCredentials: true`) with seamless 401 refresh and legacy `localStorage` token cleanup.
- Page headers, cards, forms, tables, alerts, badges, tabs, segmented controls, buttons, copy controls.

## Widget contract
- Script/data attributes: `data-bot-key`, `data-api-url`, `data-open`, `data-position`.
- `window.GlobalChatbot`; IIFE single bundle; Shadow DOM/CSS isolation; versioned cache header via `/widget/chatbot-widget.js?v=<hash>`.
- Public config/token/chat SSE flow, visitor ID, conversation restore, live human-agent message polling, message thumbs feedback, polite quota/rate-limit handling, Turnstile flow.

## Previously identified backend requests (now implemented)
- Analytics time-series endpoints (`GET /api/dashboard/analytics` — conversations, messages, leads, tokens, cost, conversion, feedback, integration success, top questions).
- Human takeover & agent reply endpoints (`PATCH /api/conversations/{id}`, `POST /api/conversations/{id}/reply`, `GET /api/public/chatbots/{key}/conversations/{id}/events`).
- Widget feedback endpoint (`POST /api/public/chatbots/{key}/messages/{id}/feedback`).
- Playground tool/source citation SSE events (`type: "tool"` and `sources`).

## Production Hardening Verification (Phases 1–8)
| Phase | Area | Verification Status | Notes |
|---|---|---|---|
| 1 | Outbound policy, Fernet encryption, CRM presets, SMTP modes, Send test, Redis/DB job retries | VERIFIED (pytest + Vitest) | Covered by `test_phase1_integrations.py`, `test_safe_http.py`, `test_phase8_regression.py`, `Admin.test.jsx` |
| 2 | Registration modes, email verification, password reset, RBAC, Team invites, HttpOnly cookies + CSRF, Redis lockout, Audit log | VERIFIED (pytest + Vitest) | Covered by `test_phase2_auth_rbac.py`, `Admin.test.jsx` |
| 3 | Prompt-injection delimiters, tool schema/confirmation/cap guards, circuit breaker & fallback, polite 429s, feedback & unanswered, RAG eval | VERIFIED (pytest + `eval_rag` + Vitest) | Covered by `test_phase3_ai_safety.py`, `scripts/eval_rag.py`, `Widget.test.jsx` |
| 4 | Async PDF/DOCX/Nemotron Parse ingestion, domain/robots/sitemap crawler, content-hash dedup, live progress | VERIFIED (pytest + build) | Covered by `test_phase4_ingestion.py` |
| 5 | Human takeover, live widget polling, time-series analytics, CSV export, GDPR erasure & retention | VERIFIED (pytest + build) | Covered by `test_phase5_takeover_analytics_gdpr.py` |
| 6 | JSON logs + `X-Request-ID`, Sentry PII scrubbing, `/metrics`, `/healthz`, `/readyz`, `/api/status`, Redis config cache, indexes | VERIFIED (pytest) | Covered by `test_phase6_observability.py` |
| 7 | Production Dockerfiles, `docker-compose.prod.yml`, Caddyfile, backup/restore, k6 load script, CI/Dependabot, docs | PARTIAL (config + pytest + Playwright syntax) | Static config & `test_phase7_deployment.py` + `docker compose config` passed; live container build & HTTPS Caddy/Postgres end-to-end run requires Docker runtime |
| 8 | Backend coverage >= 80%, Vitest frontend suites, security grep | VERIFIED | Covered by `pytest --cov-fail-under=80`, `vitest run` (widget & admin), `eval_rag` |
