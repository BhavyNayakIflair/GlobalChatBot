# Operations Runbook

## 1. LLM Provider Down / High Latency
- **Symptoms**: `gcb_llm_errors_total` spiking, circuit breaker open logs, fallback error messages in chat.
- **Actions**:
  1. Check `/api/status` and logs (`request_id` correlation).
  2. Enable `ENABLE_PROVIDER_FALLBACK=true` with `FALLBACK_PROVIDER_ORDER=nvidia,openai,anthropic,gemini` and valid provider API keys.
  3. If a single model/provider is degraded, switch default `DEFAULT_LLM_PROVIDER` or per-bot provider in admin Settings.

## 2. Redis Down / Unreachable
- **Symptoms**: `/readyz` returns `503` with `checks.redis: error:...`.
- **Impact**: Rate limiting fails soft to process-local memory; hot config cache is bypassed; new jobs stay `queued` in PostgreSQL without blocking chat requests.
- **Actions**:
  1. Inspect container: `docker compose -f docker-compose.prod.yml logs redis`
  2. Restart Redis: `docker compose -f docker-compose.prod.yml restart redis`
  3. Once healthy, `scheduler` / `worker` sweeper automatically re-enqueues pending DB jobs.

## 3. Worker Stuck / Dead-Letter Queue Growing
- **Symptoms**: `/api/status` shows `worker.worker_alive: false`, or `DeadLetterJobsIncreasing` alert fires.
- **Actions**:
  1. Check worker logs: `docker compose -f docker-compose.prod.yml logs --tail=200 worker`
  2. Restart worker gracefully (`SIGTERM` finishes in-flight job): `docker compose -f docker-compose.prod.yml restart worker`
  3. Inspect failed jobs in **Chatbots → Integrations → Dead-letter background jobs** (or `GET /api/chatbots/{id}/jobs?status=dead_letter`) and click **Retry** (`POST /api/jobs/{id}/retry`) after resolving downstream webhook/SMTP issues.

## 4. Database Restore
1. Verify backup archive first:
   `./scripts/restore_pg.sh /var/backups/global-chatbot/<archive>.dump.gz --verify-only`
2. Run full restore (stops `api`/`worker`/`scheduler`, restores dump, runs `alembic upgrade head`, restarts services):
   `./scripts/restore_pg.sh /var/backups/global-chatbot/<archive>.dump.gz`

## 5. Integration Encryption Key Rotation
1. Generate a new Fernet key:
   `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
2. Prepend the new key to `INTEGRATION_ENCRYPTION_KEY` in `.env.production`:
   `INTEGRATION_ENCRYPTION_KEY=<NEW_KEY>,<OLD_KEY>`
3. Recreate `api`, `worker`, `scheduler`. `MultiFernet` decrypts existing rows with `<OLD_KEY>` and encrypts new/updated secrets with `<NEW_KEY>`.
4. Re-encrypt existing DB rows using `crypto.rotate_secret` before removing `<OLD_KEY>`.
