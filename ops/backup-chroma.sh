#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${ROOT_DIR}/ops/backups/chroma"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
CHROMA_DIR="${ROOT_DIR}/data/chroma"
OUTPUT_FILE="${BACKUP_DIR}/chroma-${TIMESTAMP}.tar.gz"

mkdir -p "${BACKUP_DIR}"

if [[ ! -d "${CHROMA_DIR}" ]]; then
  echo "Chroma directory not found: ${CHROMA_DIR}"
  exit 1
fi

tar -C "${ROOT_DIR}/data" -czf "${OUTPUT_FILE}" chroma

find "${BACKUP_DIR}" -type f -name "*.tar.gz" -mtime +28 -delete
echo "Chroma backup written to ${OUTPUT_FILE}"
