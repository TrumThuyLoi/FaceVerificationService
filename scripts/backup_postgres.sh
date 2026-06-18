#!/usr/bin/env bash
# Backup PostgreSQL (pg_dump) for staging / internal ops (PLAN 10.4).
#
# Usage:
#   docker compose up -d postgres
#   ./scripts/backup_postgres.sh
#
# Env:
#   BACKUP_DIR   default backups/postgres (gitignored)
#   COMPOSE_FILE default docker-compose.yml:docker-compose.dev.yml
#   POSTGRES_*   from .env or compose defaults

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKUP_DIR="${BACKUP_DIR:-${ROOT}/backups/postgres}"
COMPOSE_FILES="${COMPOSE_FILE:-docker-compose.yml:docker-compose.dev.yml}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"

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

POSTGRES_USER="$(_read_env POSTGRES_USER faceverify)"
POSTGRES_PASSWORD="$(_read_env POSTGRES_PASSWORD faceverify_pw)"
POSTGRES_DB="$(_read_env POSTGRES_DB faceverify_db)"
POSTGRES_HOST="$(_read_env POSTGRES_HOST localhost)"
POSTGRES_PORT="$(_read_env POSTGRES_PORT 5432)"

mkdir -p "$BACKUP_DIR"
OUTPUT="${BACKUP_DIR}/${POSTGRES_DB}_${TIMESTAMP}.sql.gz"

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

echo "== PostgreSQL backup (PLAN 10.4) =="
echo "Database: $POSTGRES_DB"
echo "Output:   $OUTPUT"
echo

if compose ps --status running --format '{{.Service}}' 2>/dev/null | grep -q '^postgres$'; then
  compose exec -T postgres pg_dump \
    -U "$POSTGRES_USER" \
    -d "$POSTGRES_DB" \
    --no-owner \
    --no-acl \
    | gzip -9 > "$OUTPUT"
else
  if ! command -v pg_dump >/dev/null 2>&1; then
    echo "ERROR: postgres container not running and pg_dump not found on host" >&2
    exit 1
  fi
  PGPASSWORD="$POSTGRES_PASSWORD" pg_dump \
    -h "$POSTGRES_HOST" \
    -p "$POSTGRES_PORT" \
    -U "$POSTGRES_USER" \
    -d "$POSTGRES_DB" \
    --no-owner \
    --no-acl \
    | gzip -9 > "$OUTPUT"
fi

bytes="$(wc -c < "$OUTPUT" | tr -d ' ')"
echo "OK  backup written ($bytes bytes compressed)"
echo "Restore example:"
echo "  gunzip -c \"$OUTPUT\" | compose exec -T postgres psql -U $POSTGRES_USER -d $POSTGRES_DB"
