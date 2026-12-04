#!/usr/bin/env bash
# Automated PostgreSQL backup script with retention pruning and optional S3/object-storage upload.
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/global-chatbot}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.production}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVE="${BACKUP_DIR}/chatbot_${STAMP}.dump"

mkdir -p "${BACKUP_DIR}"

echo "[backup] Dumping PostgreSQL database to ${ARCHIVE}..."
if command -v pg_dump >/dev/null 2>&1 && [[ -n "${DATABASE_URL_PLAIN:-}" ]]; then
  pg_dump --format=custom --no-owner --no-acl "${DATABASE_URL_PLAIN}" -f "${ARCHIVE}"
else
  # Run inside the running postgres container without exposing host ports
  set -a
  source "${ENV_FILE}"
  set +a
  docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T postgres \
    pg_dump -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --format=custom --no-owner --no-acl > "${ARCHIVE}"
fi

gzip -f "${ARCHIVE}"
ARCHIVE_GZ="${ARCHIVE}.gz"
echo "[backup] Created ${ARCHIVE_GZ} ($(du -h "${ARCHIVE_GZ}" | cut -f1))"

if [[ -n "${BACKUP_S3_BUCKET:-}" ]]; then
  echo "[backup] Uploading to s3://${BACKUP_S3_BUCKET}/..."
  aws s3 cp "${ARCHIVE_GZ}" "s3://${BACKUP_S3_BUCKET}/$(basename "${ARCHIVE_GZ}")"
fi

echo "[backup] Pruning local backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "chatbot_*.dump.gz" -type f -mtime +"${RETENTION_DAYS}" -delete
echo "[backup] Done."
