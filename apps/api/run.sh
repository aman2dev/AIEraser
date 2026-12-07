#!/usr/bin/env sh
# Prefer the project venv so `pnpm dev` works without activating it first.
set -e
if [ -x ".venv/bin/uvicorn" ]; then
  exec .venv/bin/uvicorn app.main:app "$@"
fi
exec uvicorn app.main:app "$@"
