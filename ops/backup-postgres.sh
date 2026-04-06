#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${ROOT_DIR}/ops/backups/postgres"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
OUTPUT_FILE="${BACKUP_DIR}/postgres-${TIMESTAMP}.dump"

mkdir -p "${BACKUP_DIR}"

cd "${ROOT_DIR}"
docker compose exec -T postgres pg_isready -U "${POSTGRES_USER:-hormozi}" -d "${POSTGRES_DB:-hormozi}" >/dev/null
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-hormozi}" -d "${POSTGRES_DB:-hormozi}" -Fc \
  > "${OUTPUT_FILE}"

find "${BACKUP_DIR}" -type f -name "*.dump" -mtime +7 -delete
echo "Postgres backup written to ${OUTPUT_FILE}"
