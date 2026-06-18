#!/usr/bin/env bash
# Create MinIO buckets for local/docker dev (docs/RUN.md §4.3).
# Idempotent — safe to run before pytest, smoke, or register/verify HTTP.
#
# Usage:
#   docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d minio
#   ./scripts/init-minio.sh
#
# Bucket names match .env / compose defaults (MINIO_BUCKET_*).

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

COMPOSE_FILES="${COMPOSE_FILE:-docker-compose.yml:docker-compose.dev.yml}"

compose() {
  if [[ "$COMPOSE_FILES" == *":"* ]]; then
    local args=()
    IFS=':' read -ra files <<< "$COMPOSE_FILES"
    for f in "${files[@]}"; do
      args+=(-f "$f")
    done
    docker compose "${args[@]}" "$@"
  else
    docker compose -f "$COMPOSE_FILES" "$@"
  fi
}

_read_env() {
  local key="$1"
  local default="$2"
  if [[ -f .env ]]; then
    local line
    line="$(grep -E "^${key}=" .env 2>/dev/null | tail -1 || true)"
    if [[ -n "$line" ]]; then
      echo "${line#*=}"
      return
    fi
  fi
  echo "$default"
}

MINIO_ACCESS_KEY="$(_read_env MINIO_ACCESS_KEY minioadmin)"
MINIO_SECRET_KEY="$(_read_env MINIO_SECRET_KEY minioadmin)"
BUCKET_VERIFY="$(_read_env MINIO_BUCKET_VERIFY verify-images)"
BUCKET_REGISTER="$(_read_env MINIO_BUCKET_REGISTER register-images)"
BUCKET_DRIVERS="$(_read_env MINIO_BUCKET_DRIVERS driver-avatars)"

if ! compose ps --status running --format '{{.Service}}' 2>/dev/null | grep -qx minio; then
  echo "ERROR: minio service not running — start stack first (docs/RUN.md §4.3)" >&2
  echo "  docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d minio" >&2
  exit 1
fi

echo "== MinIO bucket init =="
echo "Compose: $COMPOSE_FILES"
echo "Buckets: $BUCKET_VERIFY, $BUCKET_REGISTER, $BUCKET_DRIVERS"
echo

compose exec minio mc alias set local http://localhost:9000 "$MINIO_ACCESS_KEY" "$MINIO_SECRET_KEY" >/dev/null

for bucket in "$BUCKET_VERIFY" "$BUCKET_REGISTER" "$BUCKET_DRIVERS"; do
  if compose exec minio mc mb "local/${bucket}" --ignore-existing >/dev/null; then
    echo "  OK    ${bucket}"
  else
    echo "  FAIL  ${bucket}" >&2
    exit 1
  fi
done

echo
echo "MinIO buckets ready."
