#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

for tool in uv npm docker; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    printf 'Missing required command: %s\n' "$tool" >&2
    exit 1
  fi
done

uv sync --no-editable --reinstall-package offensivesolver
if [ ! -d web/node_modules ]; then
  (cd web && npm install)
fi

if ! docker image inspect fuckingoffensive-sandbox >/dev/null 2>&1; then
  docker build -f sandbox/Dockerfile.sandbox -t fuckingoffensive-sandbox .
fi

uv run --no-sync offensivesolver-server &
OFFENSIVESOLVER_API_PID=$!
cleanup() {
  kill "$OFFENSIVESOLVER_API_PID" 2>/dev/null || true
  wait "$OFFENSIVESOLVER_API_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

cd web
npm run dev
