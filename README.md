# Global Chatbot Platform

A reusable, multi-tenant base for AI chatbots that go live on **any website with one `<script>` tag**.
Start each new chatbot project from here and extend it instead of starting over.

```
┌────────────── Customer website ──────────────┐      ┌──────────── Admin dashboard (React) ───────────┐
│ <script src=".../chatbot-widget.js"          │      │ chatbots · knowledge · integrations · install  │
│         data-bot-key="cb_...">               │      │ conversations · leads (CSV) · settings         │
│   → chat bubble in a Shadow DOM              │      └───────────────────────┬────────────────────────┘
└───────────────────┬──────────────────────────┘                              │ JWT
                    │ /api/public/* (SSE streaming, domain allow-list, rate limit)
                    ▼                                                          ▼
          ┌──────────────────────────── FastAPI backend ─────────────────────────────┐
          │ ChatEngine: system prompt + knowledge retrieval + history → LLM provider │
          │             → tool calls (lead capture, booking, handoff, custom APIs)   │
          │ Providers: OpenAI / NVIDIA NIM / Anthropic / Gemini / offline mock       │
          │ Integrations: email · CRM webhook · booking link · custom HTTP API       │
          └──────────────────────────────────┬───────────────────────────────────────┘
                                             ▼
                                         PostgreSQL
```

## Features

- **Website widget**: one-line embed, Shadow DOM (host CSS can't break it), streaming replies, chat survives page
  navigation, suggested questions, mobile full-screen, brand color/position/avatar/light-dark, JS API
  (`GlobalChatbot.open() / close() / toggle() / sendMessage(text) / reset()`).
- **Multi-tenant & RBAC**: companies → users (`owner`, `admin`, `member`) → chatbots; every query is tenant-scoped, admin sessions use short-lived access tokens + rotating `HttpOnly` refresh cookies with CSRF protection, and sensitive actions are recorded in the audit log. Registration defaults to `invite_only` in production (bootstrap the first owner via `python -m scripts.bootstrap_owner`).
- **Knowledge base**: add text, files (.pdf/.docx/.txt/.md/.csv/.json/.html, with optional NVIDIA Nemotron Parse OCR for scanned PDFs) or **crawled websites** (same-domain, sitemap, `robots.txt`, scheduled re-sync); chunked with per-chunk source metadata, deduplicated by content hash, embedded into **pgvector**, and searched with hybrid retrieval (vector similarity + BM25 keywords, fused by reciprocal rank).
- **Inbox, Human Takeover & GDPR**: pause the AI bot on any conversation (`open`/`pending`/`closed`), assign teammates, reply live from the dashboard (delivered to the widget via long-poll events), export conversations/leads CSV, track tokens/cost/conversion/feedback analytics, and enforce GDPR export, per-visitor erasure, and retention purge schedules.
- **Integrations**: email (SMTP), CRM/Zapier/Make/n8n webhook, booking link, custom API. Secrets are masked in the UI.
- **Security for live sites**: per-bot domain allow-list, per-visitor rate limit, message length limit, rotatable
  public key, no cookies (CORS-safe).
- **Observability & reliability**: structured JSON logging with `X-Request-ID` propagation into worker jobs, optional Sentry (`SENTRY_DSN` / `VITE_SENTRY_DSN`) with PII scrubbing, Prometheus metrics (`/metrics`), `/healthz` + `/readyz` + `/api/status`, Redis hot-config caching, and alert rules in [docs/ALERTS.md](docs/ALERTS.md).

## Quick start (local development)

Requirements: Python 3.12, Node 20+, PostgreSQL with the **pgvector** extension (>= 0.8). Easiest:
`docker compose up -d postgres` (pgvector/pgvector:pg17, listens on port **5434**). A local install works too if
`CREATE EXTENSION vector` succeeds there (e.g. `apt install postgresql-17-pgvector`).

```bash
# 1. Backend
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # set DATABASE_URL, SECRET_KEY, and provider keys (optional)
alembic upgrade head            # create tables + enable pgvector
python -m scripts.seed          # demo login + demo chatbot (prints the demo page URL)
uvicorn app.main:app --reload   # http://localhost:8000  (API docs: /docs)

# If Redis is running/configured, run the background job worker in another terminal:
#   cd backend && source venv/bin/activate && python -m app.worker

# NVIDIA NIM (optional): create a new key in NVIDIA Build and put it only in backend/.env.
# Never store API keys in source files or expose them in frontend code.
# Nemotron 3.5 Parse is for document-image parsing, not chat generation.
# Set these values in backend/.env and restart the API:
#   DEFAULT_LLM_PROVIDER=nvidia
#   NVIDIA_API_KEY=<new key>
#   NVIDIA_MODEL=nvidia/nemotron-3.5-bolt-e4b
#   NVIDIA_ENABLE_THINKING=true
# NVIDIA hosted free/trial endpoints have quotas and terms, and do not provide an SLA.

# 2. Widget bundle (the API serves it at /widget/chatbot-widget.js)
cd ../frontend/widget
npm install && npm run build    # or: npm run dev → http://localhost:5174/?key=<public key>

# 3. Admin dashboard
cd ../admin
npm install && npm run dev      # http://localhost:5173
```

Demo login: **admin@demo.com / admin12345**. Open `http://localhost:8000/demo/<public key>` to see the bot on a
simulated customer site.

### Use NVIDIA NIM from the admin UI

1. Revoke any NVIDIA key that was saved in a project text file or committed to Git. Create a replacement key in NVIDIA Build. Removing the file does not erase older Git commits; if the repository was pushed/shared, coordinate a history rewrite and rotate the key before sharing it again.
2. Create/use an NVIDIA Build key with access to this chat endpoint, then save it as `NVIDIA_API_KEY` in `backend/.env` only. Set:
   ```dotenv
   DEFAULT_LLM_PROVIDER=nvidia
   NVIDIA_MODEL=nvidia/nemotron-3.5-bolt-e4b
   NVIDIA_ENABLE_THINKING=true
   ```
   `nvidia/nemotron-3.5-bolt-e4b` is the model ID copied from the `"model"` field in your API example. The key is a separate value and belongs only in `NVIDIA_API_KEY`.
3. Ensure `ENABLE_PROVIDER_FALLBACK=false` unless you have deliberately configured valid credentials and model IDs for every fallback provider. Restart the backend after editing `.env`.
4. In the admin UI, open **Chatbots → your bot → Edit settings → AI model** and select **NVIDIA NIM**. Leave **Model** blank to use the provider default, or enter `nvidia/nemotron-3.5-bolt-e4b`. Existing bots saved with the retired Nemotron 3 Super or previous Lightning override now use `NVIDIA_MODEL`.
5. Save the bot and send a test message from its demo page. The provider key stays on the backend; the admin UI does not accept or store API keys.
6. RAG embeddings default to local feature hashing, so no OpenAI key is needed. After switching an existing installation from OpenAI embeddings, run `cd backend && venv/bin/python -m scripts.reindex_embeddings` to re-embed existing chunks. Keyword retrieval remains available if embeddings are unavailable.

The configured NVIDIA chat model must be a chat/generation endpoint. Nemotron 3.5 Parse is a specialized document-image parser and is not currently integrated. Nemotron 3.5 Rerank is available as an optional retrieval reranker (see the security/retrieval settings below); neither model is a chat model. The NVIDIA chat provider sends `chat_template_kwargs: {"enable_thinking": true}` for Bolt E4B, as in NVIDIA's example. Set the bot's **Max reply tokens** to at least 1024 to give it room for reasoning and a user-facing answer. A successful NVIDIA HTTP status does not guarantee a text answer; the backend logs an empty-completion warning and returns a visible retry message rather than storing a blank assistant reply. Do not display or return the model's internal reasoning as a substitute.

For production, do not use NVIDIA trial inference as an SLA-backed service: monitor rate limits, latency, and provider errors, and arrange an appropriate production inference plan or fallback. Set a strong `SECRET_KEY`, `DEBUG=false`, production database credentials, HTTPS `PUBLIC_BASE_URL`/`FRONTEND_URL`, and a restrictive `ADMIN_CORS_ORIGINS`; keep `backend/.env` out of source control. The provider options shown in the UI only indicate whether a key is configured; they do not prove that the key, model access, or quota is valid.

### Public widget security settings

- In production, set each chatbot's **Allowed domains**; an empty list is accepted only in development. Chat/history requests require the short-lived widget token returned by the widget config endpoint.
- Public rate limiting uses Redis when configured, with a process-local fallback if Redis is unavailable. Behind a reverse proxy, set `TRUSTED_PROXY_IPS` to the exact proxy IPs/CIDRs and configure Uvicorn's `--forwarded-allow-ips` to the same trusted addresses; never trust arbitrary forwarded headers.
- `CHATBOT_DAILY_MESSAGE_QUOTA` sets the daily generated-message cap per bot (default `1000`). Tenant daily and monthly quotas also apply.
- Optionally enable Cloudflare Turnstile by setting both `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY` in `backend/.env`. If enabled, widget chat requests require a valid challenge; leave both blank to disable.
- Knowledge URL ingestion, custom API tools and CRM webhooks use the shared outbound HTTP client (`app/core/safe_http.py`). By default it rejects non-public DNS results, pins the checked address for the connection, validates each ingestion redirect before following it, disallows redirects for credentialed POSTs, caps response bodies at 5 MiB, and requires HTTPS on port 443. For self-hosted webhooks (e.g. n8n on `http://localhost:5678` or Docker `http://n8n:5678`), add exact hosts, `host:port`, or CIDRs to `OUTBOUND_ALLOWED_HOSTS` (cloud metadata ranges like `169.254.0.0/16` remain always blocked).
- Integration secrets (`secret`, `auth_token`, `smtp_password`, `headers`) are encrypted at rest with Fernet (`INTEGRATION_ENCRYPTION_KEY`, supporting comma-separated rotation keys) and decrypted only inside the worker or test runner.
- CRM webhook deliveries and emails are queued via Redis (failing soft to DB-backed `queued` status for the worker sweeper when Redis is down) and support `conversation.started`, `lead.created`, `handoff.requested`, `booking.offered`, `conversation.ended`, and `message.created`, HMAC-SHA256 signatures (`X-Webhook-Signature`), CRM presets, SMTP `none`/`starttls`/`ssl` modes, and **Send test** in the Integrations UI. See [docs/webhooks.md](docs/webhooks.md) for payload schemas and an n8n setup example.
- To use NVIDIA's hosted reranker for hybrid retrieval, set `RERANKER_PROVIDER=nvidia` and provide `NVIDIA_RERANK_API_KEY` (or a key with reranker access in `NVIDIA_API_KEY`). It calls NVIDIA's reranking endpoint; on a logged provider/API error it falls back to the local keyword reranker. Scanned PDFs automatically fall back to NVIDIA Nemotron Parse when `NVIDIA_API_KEY` is configured and extracted text is minimal.

Tests & Quality Checks:
- Backend tests + coverage: `cd backend && venv/bin/python -m pytest --cov=app --cov-fail-under=80` (SQLite + mock LLM, no external services required).
- RAG Evaluation: `cd backend && venv/bin/python -m scripts.eval_rag` (golden-question retrieval hit-rate and answer checks against the mock provider).
- Admin dashboard: `cd frontend/admin && npm run lint && npm run test && npm run build`
- Embeddable widget: `cd frontend/widget && npm run lint && npm run test && npm run build`

## Putting a bot on a live website

1. Dashboard → *Chatbots* → your bot → **Install & test** → copy the snippet:
   ```html
   <script src="https://api.yourdomain.com/widget/chatbot-widget.js"
           data-bot-key="cb_xxx" data-api-url="https://api.yourdomain.com" defer></script>
   ```
2. Paste before `</body>` (site template, WordPress footer, Shopify theme, Google Tag Manager…).
3. Add the site's domain under **Allowed websites**.

Optional script attributes: `data-open="true"` (open on load), `data-position="left"`.

## Production deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), [docs/RUNBOOK.md](docs/RUNBOOK.md), and [docs/SECURITY.md](docs/SECURITY.md) for the full production guide, backup/restore scripts, and incident runbook.

```bash
cp .env.production.example .env.production   # fill secrets, DOMAIN, and keys
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Before going live:
- Set a strong `SECRET_KEY`, `APP_ENV=production`, `PUBLIC_BASE_URL=https://api.yourdomain.com`.
- Build the admin with `VITE_API_URL=https://api.yourdomain.com` (compose build arg).
- Put the API behind HTTPS (`deploy/Caddyfile` handles automatic HTTPS, HSTS, security headers, and SSE buffering disablement).
- Rate limiting and login lockouts automatically use Redis when `REDIS_URL` is configured, with a process-local fallback for dev/single-node setups.

## Project layout

```
backend/
  app/
    main.py                  FastAPI app, CORS, widget static files, /demo page
    core/                    config (.env), database, security (JWT, argon2), rate limiter
    models/                  SQLAlchemy models: Tenant, User, Chatbot, KnowledgeDocument/Chunk,
                             Conversation, Message, Lead, Integration
    schemas/                 Pydantic request/response models
    api/routes/              auth, chatbots, knowledge, conversations+leads+stats, integrations, public (widget)
    ai/
      engine.py              ChatEngine: prompt → retrieval → LLM stream → tool loop → persist
      knowledge.py           chunking, URL/HTML extraction, retrievers (BM25, pgvector, hybrid)
      embeddings.py          Embedder interface, OpenAI(-compatible), offline hash embedder
      providers/             LLMProvider interface, OpenAI-compatible, NVIDIA, Mock
      tools/                 Tool base + registry; lead_capture, booking, email (handoff), custom_api
    integrations/            catalogue (INTEGRATION_TYPES) + email / crm / booking / custom_api clients
    services/notifications.py  lead → CRM webhook / email fan-out
  migrations/                Alembic
  scripts/seed.py            demo data
  scripts/reindex_embeddings.py  (re-)embed chunks after enabling vectors or changing model
  tests/
frontend/
  widget/                    embeddable widget → dist/chatbot-widget.js (single IIFE file)
  admin/                     admin dashboard (React Router, axios)
```

## Extending for a new project

| You need… | Do this |
|---|---|
| A new LLM (Anthropic, Gemini, Azure…) | Implement `LLMProvider.stream()` in `app/ai/providers/`, add it to `PROVIDERS` and `PROVIDER_METADATA`. OpenAI-compatible servers can reuse the shared adapter with provider-specific settings. |
| A new bot action | Subclass `Tool` in `app/ai/tools/`, decorate with `@register`, import it in `tools/__init__.py`. It appears in the dashboard automatically. Set `requires_integration` if it needs config. |
| A one-off client API (order status, stock…) | No code: dashboard → Integrations → **Custom API tool**. |
| A new integration type | Add an entry to `INTEGRATION_TYPES` (fields render as a form automatically) and its client module under `app/integrations/`. |
| A different embedding model | Set `EMBEDDING_MODEL` (any OpenAI-compatible `/embeddings` endpoint via `EMBEDDING_BASE_URL`), then `python -m scripts.reindex_embeddings`. If the vector size changes, update `EMBEDDING_DIMENSIONS` and add a migration resizing `knowledge_chunks.embedding`. Other vendors: implement `Embedder` in `app/ai/embeddings.py` and add it to `EMBEDDERS`. |
| Tune retrieval | `RETRIEVAL_MODE` (`hybrid`/`vector`/`bm25`), `RETRIEVAL_TOP_K`, `VECTOR_MIN_SIMILARITY`. Custom ranking (reranker, metadata filters): implement `Retriever` and return it from `get_retriever()`. |
| Client-specific UI | Theme options live in `Chatbot.theme`; widget styles are in `frontend/widget/src/styles/widget.css`. |
| More data per lead/conversation | `Lead.data` and `Conversation.meta` are JSON columns; the widget already sends `page_url`, referrer and language. |

After changing models: `alembic revision --autogenerate -m "..." && alembic upgrade head`.
