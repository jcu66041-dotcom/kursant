#!/bin/sh
# ---------------------------------------------------------------------------
# PostgreSQL logical backup helper. Run inside the postgres container:
#   docker compose exec postgres sh /backup.sh
# Or schedule it via cron on the host:
#   0 3 * * * docker compose exec -T postgres sh /backup.sh
# Backups land in /backups inside the container. Mount a host volume over
# /backups (or adjust BACKUP_DIR) to persist them.
# ---------------------------------------------------------------------------
set -e

BACKUP_DIR="${BACKUP_DIR:-/backups}"
mkdir -p "${BACKUP_DIR}"

TS="$(date +%Y%m%d_%H%M%S)"
DB="${POSTGRES_DB:-dutynotify}"
USER="${POSTGRES_USER:-dutynotify}"

pg_dump -U "${USER}" -d "${DB}" -F c \
  -f "${BACKUP_DIR}/${DB}_${TS}.dump"

# Keep only the 14 most recent backups.
ls -1t "${BACKUP_DIR}/${DB}_"*.dump 2>/dev/null | tail -n +15 | xargs -r rm -f

echo "[backup] done: ${BACKUP_DIR}/${DB}_${TS}.dump"
