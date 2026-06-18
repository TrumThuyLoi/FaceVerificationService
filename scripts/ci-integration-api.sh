#!/usr/bin/env bash
# Local reproduction of CI integration-api job (PLAN 10.2).
# Requires: Postgres :5432 + MinIO :9000 (docker compose up -d postgres minio).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

export API_KEY="${API_KEY:-test-api-key}"
export POSTGRES_HOST="${POSTGRES_HOST:-localhost}"
export POSTGRES_PORT="${POSTGRES_PORT:-5432}"
export POSTGRES_USER="${POSTGRES_USER:-faceverify}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-faceverify_pw}"
export POSTGRES_DB="${POSTGRES_DB:-faceverify_db}"
export MINIO_ENDPOINT="${MINIO_ENDPOINT:-http://localhost:9000}"
export MINIO_ACCESS_KEY="${MINIO_ACCESS_KEY:-minioadmin}"
export MINIO_SECRET_KEY="${MINIO_SECRET_KEY:-minioadmin}"
export LOG_LEVEL="${LOG_LEVEL:-WARNING}"

echo "== Alembic migrate =="
alembic upgrade head
alembic current

echo
echo "== MinIO buckets =="
python scripts/ci_init_minio_buckets.py

echo
echo "== integration-api tests =="
pytest tests/integration/test_api_contract.py -m integration_api -q -rs
