#!/usr/bin/env bash
set -euo pipefail

# NM Health AI — Daily Full Backup (PostgreSQL 16 + Uploaded Exam Files)
# Keeps 14 days locally in /opt/backups/nm-health/
# Optional off-site sync to Cloudflare R2 if R2_BUCKET and rclone remote "r2" are configured.

BACKUP_DIR="/opt/backups/nm-health"
STAMP="$(date +%F_%H%M)"
mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

# 1. PostgreSQL full compressed dump (uses exact container POSTGRES_USER / POSTGRES_DB)
docker exec nm-health-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip -9 > "${BACKUP_DIR}/db_${STAMP}.sql.gz"

# 2. Private storage (patient exam PDFs, images, generated PDFs)
docker exec nm-health-api tar czf - -C /app/data private_storage \
  > "${BACKUP_DIR}/storage_${STAMP}.tar.gz"

chmod 600 "${BACKUP_DIR}/db_${STAMP}.sql.gz" "${BACKUP_DIR}/storage_${STAMP}.tar.gz"

# 3. Local 14-day retention
find "${BACKUP_DIR}" -type f \( -name "db_*.sql.gz" -o -name "storage_*.tar.gz" \) -mtime +14 -delete

# 4. Optional off-site mirror to Cloudflare R2 (if configured via rclone)
if command -v rclone >/dev/null 2>&1 && rclone listremotes 2>/dev/null | grep -q '^r2:'; then
  R2_TARGET="${R2_BACKUP_PATH:-r2:nm-health-backups}"
  rclone copy "${BACKUP_DIR}/db_${STAMP}.sql.gz" "${R2_TARGET}/db/" --quiet
  rclone copy "${BACKUP_DIR}/storage_${STAMP}.tar.gz" "${R2_TARGET}/storage/" --quiet
fi

echo "[$(date -Is)] NM Health AI backup completed: db_${STAMP}.sql.gz + storage_${STAMP}.tar.gz"
