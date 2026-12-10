#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec python3 "${ROOT}/../sync-env/sync_env.py" \
  "${ROOT}/deploy/example/.env.dev.example" \
  "+${ROOT}/deploy/.env.dev" \
  "+${ROOT}/deploy/.env.preprod" \
  "+${ROOT}/deploy/.env.prod" \
  "${ROOT}/deploy/example/.env.preprod.example" \
  "${ROOT}/deploy/example/.env.prod.example"
