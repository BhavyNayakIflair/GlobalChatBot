# Production Deployment Guide

This guide covers deploying Global Chatbot on a single VPS using `docker-compose.prod.yml` with automatic HTTPS via Caddy, plus notes for scaling.

## 1. Prerequisites
- Linux VPS (4 vCPU / 8 GB RAM recommended for ~50 concurrent SSE streams)
- Docker Engine & Docker Compose v2
- DNS `A`/`AAAA` record pointing `DOMAIN` (e.g. `chat.yourdomain.com`) to the server IP, with ports `80` and `443` open.

## 2. Configure Production Environment
```bash
cp .env.production.example .env.production
```
Generate strong secrets and fill `.env.production`:
```bash
# SECRET_KEY
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
# INTEGRATION_ENCRYPTION_KEY (Fernet)
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
Ensure:
- `POSTGRES_PASSWORD` and `REDIS_PASSWORD` are strong random passwords (never `change_me`).
- `REGISTRATION_MODE=invite_only` (default in production).
- `PUBLIC_BASE_URL` and `FRONTEND_URL` use `https://`.

## 3. Deploy & Bootstrap First Owner
```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```
The one-shot `migrate` service runs `alembic upgrade head` before `api`, `worker`, and `scheduler` start.

Create the initial workspace owner:
```bash
docker compose --env-file .env.production -f docker-compose.prod.yml exec api \
  python -m scripts.bootstrap_owner --email owner@yourdomain.com --password 'StrongPassword1' --company "Acme Corp"
```
Verify readiness:
```bash
curl -fsS https://chat.yourdomain.com/readyz
```

## 4. Zero-Downtime Rollout & Rollback
### Rollout
1. Build new images: `docker compose --env-file .env.production -f docker-compose.prod.yml build api worker scheduler admin`
2. Run backward-compatible Alembic migrations once: `docker compose --env-file .env.production -f docker-compose.prod.yml run --rm migrate`
3. Recreate services sequentially: `docker compose --env-file .env.production -f docker-compose.prod.yml up -d --no-deps api worker scheduler admin`

### Rollback
1. If a DB migration needs rollback: `docker compose --env-file .env.production -f docker-compose.prod.yml run --rm migrate alembic downgrade -1`
2. Re-deploy the previous image tag and restart `api`, `worker`, `scheduler`, `admin`.

## 5. Backups, Redis Persistence & RPO/RTO
- **PostgreSQL backups**: Schedule `scripts/backup_pg.sh` via cron (e.g. every 6 hours, optionally setting `BACKUP_S3_BUCKET`):
  ```cron
  0 */6 * * * cd /opt/global-chatbot && ./scripts/backup_pg.sh >> /var/log/gcb-backup.log 2>&1
  ```
- **Restore**: `./scripts/restore_pg.sh /var/backups/global-chatbot/chatbot_YYYYMMDDTHHMMSSZ.dump.gz` (use `--verify-only` to test archive integrity non-destructively).
- **Redis persistence**: `docker-compose.prod.yml` enables `--appendonly yes --appendfsync everysec` on `redis_data` volume.
- **RPO / RTO targets**: With 6-hourly `pg_dump` + Redis AOF (1s fsync), PostgreSQL RPO is ≤ 6 hours (or near-zero with WAL archiving/managed Postgres) and RTO is ≤ 15 minutes; Redis queue RPO is ≤ 1 second, and DB-persisted `jobs` records are automatically re-swept if Redis is lost.

## 6. Scaling & Capacity Notes
- **API**: Scale `WEB_CONCURRENCY` (Uvicorn workers) or `api` replicas behind Caddy/load balancer.
- **Workers**: `docker compose -f docker-compose.prod.yml up -d --scale worker=3`
- **Load testing**: Run `loadtest/k6_chat_stream.js` (`k6 run -e BASE_URL=https://chat.yourdomain.com -e BOT_KEY=cb_xxx loadtest/k6_chat_stream.js`). On a 4-vCPU VPS with 4 Uvicorn workers and pgvector HNSW, expect ~40-60 concurrent SSE streams with mock/fast upstreams at p95 < 2.5s (actual throughput depends on upstream LLM latency).
