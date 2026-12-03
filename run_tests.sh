#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${ROOT}"
VENV="${ROOT}/.venv"
DEFAULT_PYTEST_OPTS=(-v --tb=line --color=yes --cov=app --cov-report=term-missing)

usage() {
    cat <<'EOF'
Usage: ./run_tests.sh [-s|--staged] [-h|--help] [-- pytest-args]

  -s, --staged   only staged tests (tests/**/test_*.py)
  -h, --help     this help

Remaining arguments are passed to pytest (default flags stay).
Pytest's own -s (no capture): ./run_tests.sh -- -s
EOF
}

STAGED=0
ARGS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        -h|--help) usage; exit 0 ;;
        -s|--staged) STAGED=1; shift ;;
        --) shift; ARGS+=("$@"); break ;;
        *) ARGS+=("$1"); shift ;;
    esac
done

if [[ ! -x "${VENV}/bin/python" ]]; then
    echo "[ERROR] Missing .venv — create: python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt" >&2
    exit 1
fi

"${VENV}/bin/pip" install -q -r requirements-dev.txt

if [[ ${STAGED} -eq 1 ]]; then
    mapfile -t tests < <(git diff --cached --name-only --diff-filter=ACMR -- ':(glob)tests/**/test_*.py')
    if [[ ${#tests[@]} -eq 0 ]]; then
        echo "[ERROR] No staged test files (tests/**/test_*.py)" >&2
        exit 1
    fi
    printf '  %s\n' "${tests[@]}"
    echo ""
    set -- "${tests[@]}" "${DEFAULT_PYTEST_OPTS[@]}" ${ARGS[@]+"${ARGS[@]}"}
else
    if [[ ${#ARGS[@]} -eq 0 ]]; then
        set -- tests/ "${DEFAULT_PYTEST_OPTS[@]}"
    else
        set -- "${ARGS[@]}" "${DEFAULT_PYTEST_OPTS[@]}"
    fi
fi

exec "${VENV}/bin/python" -m pytest "$@"
