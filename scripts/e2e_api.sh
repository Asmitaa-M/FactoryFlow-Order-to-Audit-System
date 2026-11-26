#!/usr/bin/env bash
# Recreate the end-to-end database from scratch, migrate, seed master data and start the API.
set -euo pipefail
: "${E2E_DATABASE_URL:?}" "${JWT_SECRET:?}" "${SEED_DEMO_PASSWORD:?}"
case "${E2E_DATABASE_URL##*/}" in *e2e*) ;; *) echo "E2E database name must contain 'e2e'" >&2; exit 1 ;; esac
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export DATABASE_URL="$E2E_DATABASE_URL"
python - <<'PY'
import os, psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
with psycopg.connect(url, autocommit=True) as c:
    c.execute("DROP SCHEMA public CASCADE")
    c.execute("CREATE SCHEMA public")
PY
cd "$ROOT/backend"
alembic upgrade head
python "$ROOT/scripts/seed_benchmark.py"
exec uvicorn app.main:app --host 127.0.0.1 --port 8100
