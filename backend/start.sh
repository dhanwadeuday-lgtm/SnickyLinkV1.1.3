#!/usr/bin/env bash
# Render start command: seed the DB (idempotent — skips work if already seeded),
# then serve. Render injects $PORT; Postgres URL comes from $DATABASE_URL.
set -e

echo "[start] SNICKY_ENV=${SNICKY_ENV:-development}  PORT=${PORT:-8000}"

# seed.py only inserts when the library / demo users are missing, so it is
# safe to run on every boot.
python seed.py || echo "[start] seed skipped/failed (continuing)"

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
