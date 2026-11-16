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
- **Multi-tenant**: companies → users → chatbots; every query is tenant-scoped.
- **Knowledge base**: add text, files (.txt/.md/.csv/.json/.html) or **web page URLs**; chunked, embedded into
  **pgvector**, and searched with hybrid retrieval (vector similarity + BM25 keywords, fused by reciprocal rank).
- **Tools / actions**: lead capture, appointment booking, human handoff by email, and any HTTP API as a tool,
  all configured from the dashboard with no code.
- **Integrations**: email (SMTP), CRM/Zapier/Make/n8n webhook, booking link, custom API. Secrets are masked in the UI.
- **Security for live sites**: per-bot domain allow-list, per-visitor rate limit, message length limit, rotatable
  public key, no cookies (CORS-safe).
- **Works without an API key**: a deterministic *mock* provider answers from the knowledge base and triggers tools,
  so you can develop and demo for free.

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

# NVIDIA NIM (optional): create a new key in NVIDIA Build and put it only in backend/.env.
# Never store API keys in source files or expose them in frontend code.
# Nemotron 3.5 Parse is for document-image parsing, not chat generation.
# Set these values in backend/.env and restart the API:
#   DEFAULT_LLM_PROVIDER=nvidia
#   NVIDIA_API_KEY=<new key>
#   NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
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
2. Save the replacement as `NVIDIA_API_KEY` in `backend/.env` only; set `DEFAULT_LLM_PROVIDER=nvidia` and use the chat model `nvidia/nemotron-3.5-lightning-30b-a3b`.
3. Restart the backend. In the admin UI, open **Chatbots → your bot → Edit settings → AI model** and select **NVIDIA NIM**. Leave **Model** blank to use the provider default, or enter the model ID above. Clear any saved override for the retired model.
4. Save the bot and send a test message from its demo page. The provider key stays on the backend; the admin UI does not accept or store API keys.
5. RAG embeddings default to local feature hashing, so no OpenAI key is needed. After switching an existing installation from OpenAI embeddings, run `cd backend && venv/bin/python -m scripts.reindex_embeddings` to re-embed existing chunks. Keyword retrieval remains available if embeddings are unavailable.

For production, do not use NVIDIA trial inference as an SLA-backed service: monitor rate limits, latency, and provider errors, and arrange an appropriate production inference plan or fallback. Set a strong `SECRET_KEY`, `DEBUG=false`, production database credentials, HTTPS `PUBLIC_BASE_URL`/`FRONTEND_URL`, and a restrictive `ADMIN_CORS_ORIGINS`; keep `backend/.env` out of source control. The provider options shown in the UI only indicate whether a key is configured; they do not prove that the key, model access, or quota is valid.

Tests: `cd backend && venv/bin/python -m pytest` (SQLite + mock LLM, no services needed).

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

```bash
docker compose up --build -d     # postgres + api (:8000, runs migrations) + admin (:5173)
```

Before going live:
- Set a strong `SECRET_KEY`, `APP_ENV=production`, `PUBLIC_BASE_URL=https://api.yourdomain.com`.
- Build the admin with `VITE_API_URL=https://api.yourdomain.com` (compose build arg).
- Put the API behind HTTPS (nginx/Caddy/Cloud load balancer). Disable response buffering for
  `/api/public/*/chat/stream` (the API already sends `X-Accel-Buffering: no` for nginx).
- The rate limiter is in-memory. With more than one API replica, move it to Redis (`app/core/rate_limit.py`).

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
