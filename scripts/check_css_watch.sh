#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

pids=()
for pid in $(pgrep -f 'tailwindcss.*--watch' || true); do
    if [[ "$(readlink -f "/proc/${pid}/cwd" 2>/dev/null)" == "${ROOT}" ]]; then
        pids+=("${pid}")
    fi
done
if [[ ${#pids[@]} -eq 0 ]]; then
    exit 1
fi
printf '%s\n' "${pids[@]}"
