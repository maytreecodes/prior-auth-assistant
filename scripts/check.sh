#!/usr/bin/env bash
# Runs every pre-commit check: backend lint, format, typecheck, tests; frontend lint, typecheck, tests and build.
# Used by CI and by Git Bash. On PowerShell use scripts/check.ps1. Integration tests need the DB:
#   docker compose up -d db
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== backend =="
(
  cd backend
  uv run ruff check . ../scripts
  uv run ruff format --check . ../scripts
  uv run mypy app
  uv run pytest -q
)

if [ -f frontend/package.json ]; then
  echo "== frontend =="
  (
    cd frontend
    npm run lint
    npm run typecheck
    npm test
    npm run build
  )
fi
echo "All checks passed."
