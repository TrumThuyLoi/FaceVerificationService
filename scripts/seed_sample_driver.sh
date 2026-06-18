#!/usr/bin/env bash
# Seed a sample driver via POST /drivers/register (PLAN 10.4).
#
# Usage (stack up, models available, alembic migrated, MinIO buckets ready):
#   ./scripts/init-minio.sh
#   ./scripts/seed_sample_driver.sh
#
# Env:
#   BASE_URL          default http://localhost:8000
#   API_KEY           default from .env or dev-api-key-change-me
#   DRIVER_ID         default D001
#   DRIVER_FULL_NAME  default "Sample Driver"
#   SEED_IMAGE        default tests/fixtures/images/verify_face.jpg
#   FORCE=1           delete existing driver row before register

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BASE_URL="${BASE_URL:-http://localhost:8000}"
DRIVER_ID="${DRIVER_ID:-D001}"
DRIVER_FULL_NAME="${DRIVER_FULL_NAME:-Sample Driver}"
SEED_IMAGE="${SEED_IMAGE:-${ROOT}/tests/fixtures/images/verify_face.jpg}"
COMPOSE_FILES="${COMPOSE_FILE:-docker-compose.yml:docker-compose.dev.yml}"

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

API_KEY="${API_KEY:-$(_read_env API_KEY dev-api-key-change-me)}"
POSTGRES_USER="$(_read_env POSTGRES_USER faceverify)"
POSTGRES_DB="$(_read_env POSTGRES_DB faceverify_db)"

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

if [[ ! -f "$SEED_IMAGE" ]]; then
  echo "ERROR: seed image not found: $SEED_IMAGE" >&2
  echo "  Run: python scripts/generate_test_fixtures.py (needs data/CFBD/)" >&2
  exit 1
fi

echo "== Seed sample driver (PLAN 10.4) =="
echo "Base URL:  $BASE_URL"
echo "Driver ID: $DRIVER_ID"
echo "Image:     $SEED_IMAGE"
echo

health_json="$(curl -sf "$BASE_URL/health")" || {
  echo "ERROR: GET /health failed — is the app running?" >&2
  exit 1
}
python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get('success') else 1)" <<< "$health_json"

if [[ "${FORCE:-0}" == "1" ]]; then
  if compose ps --status running --format '{{.Service}}' 2>/dev/null | grep -q '^postgres$'; then
    echo "FORCE=1 — removing existing driver $DRIVER_ID from Postgres"
    compose exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      -c "DELETE FROM drivers WHERE driver_id='${DRIVER_ID}';" >/dev/null || true
  else
    echo "WARN: postgres container not running — skip DELETE (register may return DRIVER_ALREADY_EXISTS)" >&2
  fi
fi

register_tmp="$(mktemp)"
http_code="$(curl -sS -o "$register_tmp" -w '%{http_code}' -X POST "$BASE_URL/drivers/register" \
  -H "X-API-Key: $API_KEY" \
  -F "driver_id=${DRIVER_ID}" \
  -F "full_name=${DRIVER_FULL_NAME}" \
  -F "image=@${SEED_IMAGE};type=image/jpeg")" || {
  echo "ERROR: POST /drivers/register — network failure" >&2
  rm -f "$register_tmp"
  exit 1
}
register_json="$(cat "$register_tmp")"
rm -f "$register_tmp"

if [[ "$http_code" != "200" ]]; then
  echo "ERROR: POST /drivers/register returned HTTP $http_code" >&2
  echo "$register_json" >&2
  echo "Hint: kiểm tra API_KEY khớp container (.env vs docker-compose.yml)" >&2
  exit 1
fi

echo "$register_json" | python3 -m json.tool

python3 -c "
import json, sys
body = json.load(sys.stdin)
if body.get('success'):
    path = (body.get('data') or {}).get('reference_image_path')
    print(f'OK  driver {path!r} registered')
    sys.exit(0)
code = (body.get('error') or {}).get('code', 'UNKNOWN')
print(f'FAIL  register error: {code}', file=sys.stderr)
sys.exit(1)
" <<< "$register_json"
