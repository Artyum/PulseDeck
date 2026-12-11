#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${PULSEDECK_IMAGE:-pulsedeck:demo}"

BUILD_ARGS=()
[[ "${NO_CACHE:-}" == "1" ]] && BUILD_ARGS+=(--no-cache)

docker build "${BUILD_ARGS[@]}" -f "${ROOT}/deploy/Dockerfile" -t "${IMAGE}" "${ROOT}"
echo "Built ${IMAGE}"
