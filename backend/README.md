# Backend (FastAPI)

See the [root README](../README.md) for setup and architecture.

```bash
source venv/bin/activate
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload     # http://localhost:8000/docs
python -m pytest                  # tests use SQLite + the mock LLM
```

API groups (all under `/api`):

| Prefix | Auth | Purpose |
|---|---|---|
| `/auth` | – / JWT | register (creates tenant + owner), login, me |
| `/chatbots` | JWT | CRUD, `/options`, `/{id}/embed`, `/{id}/rotate-key` |
| `/chatbots/{id}/knowledge` | JWT | `text`, `url`, `file` uploads; list/delete |
| `/chatbots/{id}/integrations`, `/integrations/types` | JWT | integration CRUD + form schema |
| `/conversations`, `/leads`, `/leads/export`, `/dashboard/stats` | JWT | inbox, leads, CSV, counters |
| `/public/chatbots/{public_key}/…` | none (domain allow-list) | `config`, `chat`, `chat/stream` (SSE), conversation history |
