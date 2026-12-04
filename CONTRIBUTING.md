# Contributing

## Local Development Setup
1. Start PostgreSQL + Redis:
   `docker compose up -d postgres redis`
2. Backend:
   ```bash
   cd backend
   python3 -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   alembic upgrade head
   python -m scripts.seed
   uvicorn app.main:app --reload
   ```
3. Widget & Admin:
   ```bash
   cd frontend/widget && npm install && npm run build
   cd ../admin && npm install && npm run dev
   ```

## Checks Before Submitting a PR
- Backend tests: `cd backend && pytest`
- RAG evaluation: `cd backend && python -m scripts.eval_rag`
- Admin frontend: `cd frontend/admin && npm run lint && npm run test && npm run build`
- Widget frontend: `cd frontend/widget && npm run lint && npm run test && npm run build`
- Never commit `.env`, `.env.local`, `.env.production`, API keys, or `__pycache__`.
