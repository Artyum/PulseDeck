#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY="${ROOT}/deploy"

watcher_pids="$("${ROOT}/scripts/check_css_watch.sh" || true)"
if [[ -n "${watcher_pids}" ]]; then
    kill ${watcher_pids} 2>/dev/null || true
    echo "[CSS] Watcher stopped"
fi

docker compose --env-file "${DEPLOY}/.env.dev" -f "${DEPLOY}/docker-compose.dev.yml" down --remove-orphans || true
docker rm -f pulsedeck_dev pulsedeck_dev_worker pulsedeck_dev_migrate >/dev/null 2>&1 || true
