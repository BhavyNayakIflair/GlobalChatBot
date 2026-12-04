#!/usr/bin/env bash
# Verified PostgreSQL restore script from a .dump.gz archive.
# Usage: ./scripts/restore_pg.sh /path/to/chatbot_20261204T000000Z.dump.gz [--verify-only]
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <backup.dump.gz> [--verify-only]" >&2
  exit 1
fi

ARCHIVE_GZ="$1"
VERIFY_ONLY="${2:-}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.production}"

if [[ ! -f "${ARCHIVE_GZ}" ]]; then
  echo "Backup file not found: ${ARCHIVE_GZ}" >&2
  exit 1
fi

TMP_DUMP="$(mktemp /tmp/restore_XXXXXX.dump)"
trap 'rm -f "${TMP_DUMP}"' EXIT
gzip -dc "${ARCHIVE_GZ}" > "${TMP_DUMP}"

if [[ "${VERIFY_ONLY}" == "--verify-only" ]]; then
  echo "[restore] Verifying archive integrity with pg_restore --list..."
  if command -v pg_restore >/dev/null 2>&1; then
    pg_restore --list "${TMP_DUMP}" >/dev/null
  else
    docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T postgres pg_restore --list < "${TMP_DUMP}" >/dev/null
  fi
  echo "[restore] Archive checksum/TOC verified successfully."
  exit 0
fi

set -a
source "${ENV_FILE}"
set +a

echo "[restore] Stopping api, worker, scheduler before restoring database..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" stop api worker scheduler || true

echo "[restore] Restoring ${ARCHIVE_GZ} into ${POSTGRES_DB}..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T postgres \
  pg_restore -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --clean --if-exists --no-owner --no-acl < "${TMP_DUMP}"

echo "[restore] Running alembic upgrade head to ensure schema alignment..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" run --rm migrate

echo "[restore] Starting api, worker, scheduler..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d api worker scheduler
echo "[restore] Restore completed."
