#!/usr/bin/env bash
# scripts/backup.sh — tarball data/ for nightly backup.
# Usage:  ./scripts/backup.sh           # uses defaults
#         BACKUP_DIR=/srv/backups ./scripts/backup.sh
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-${PROJECT_ROOT}/backups}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="${BACKUP_DIR}/autosu_data_${TIMESTAMP}.tar.gz"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

mkdir -p "${BACKUP_DIR}"

# Stop the service briefly to flush writes (optional but safer).
if command -v systemctl >/dev/null && systemctl is-active --quiet autosu-studio.service; then
    echo "Stopping autosu-studio.service briefly…"
    sudo systemctl stop autosu-studio.service
    RESTART=1
else
    RESTART=0
fi

trap '[ "$RESTART" = "1" ] && sudo systemctl start autosu-studio.service' EXIT

cd "${PROJECT_ROOT}"
tar -czf "${BACKUP_FILE}" \
    --exclude='data/uploads/*' \
    --exclude='data/outputs/*' \
    --exclude='__pycache__' \
    data/

echo "✅ Backup written: ${BACKUP_FILE}"
echo "   Size: $(du -h "${BACKUP_FILE}" | cut -f1)"

# Cleanup old backups
find "${BACKUP_DIR}" -name 'autosu_data_*.tar.gz' -mtime +${RETENTION_DAYS} -delete
echo "🗑️  Cleaned backups older than ${RETENTION_DAYS} days"
