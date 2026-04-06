#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 /path/to/backup.dump"
  exit 1
fi

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_FILE="$1"

if [[ ! -f "${BACKUP_FILE}" ]]; then
  echo "Backup file not found: ${BACKUP_FILE}"
  exit 1
fi

cd "${ROOT_DIR}"
docker compose exec -T postgres pg_isready -U "${POSTGRES_USER:-hormozi}" -d "${POSTGRES_DB:-hormozi}" >/dev/null
cat "${BACKUP_FILE}" | docker compose exec -T postgres pg_restore \
  -U "${POSTGRES_USER:-hormozi}" \
  -d "${POSTGRES_DB:-hormozi}" \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges

echo "Postgres restore completed from ${BACKUP_FILE}"
