#!/usr/bin/env bash
# Smoke test stack Docker (docs/RUN.md §5.3, §5.5).
# Usage (dev local — bind-mount models/):
#   python scripts/fetch_models.py
#   docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
#   ./scripts/init-minio.sh
#   docker compose -f docker-compose.yml -f docker-compose.dev.yml exec app alembic upgrade head
#   ./scripts/docker-smoke.sh
# Production (volume model_storage đã có weight): COMPOSE_FILE=docker-compose.yml ./scripts/docker-smoke.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BASE_URL="${SMOKE_BASE_URL:-http://localhost:8000}"
API_KEY="${API_KEY:-dev-api-key-change-me}"
FIXTURE="${ROOT}/tests/fixtures/images/verify_face.jpg"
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

pass=0
fail=0

check() {
  local name="$1"
  shift
  if "$@"; then
    echo "  PASS  $name"
    pass=$((pass + 1))
  else
    echo "  FAIL  $name"
    fail=$((fail + 1))
  fi
}

echo "== Docker smoke (Phase 1) =="
echo "Base URL: $BASE_URL"
echo "Compose:  $COMPOSE_FILES"
echo

echo "[1/6] docker compose ps"
if compose ps --format json >/dev/null 2>&1; then
  compose ps
else
  echo "  SKIP  docker compose ps (daemon unavailable — continuing HTTP checks)"
fi
echo

echo "[2/6] service health (postgres, minio, app)"
if compose ps --status running --format '{{.Service}}' >/dev/null 2>&1; then
  for svc in postgres minio app; do
    status="$(compose ps --status running --format '{{.Service}}' 2>/dev/null | grep -c "^${svc}$" || true)"
    check "$svc running" test "$status" -eq 1
  done
else
  echo "  SKIP  container checks (docker daemon unavailable)"
fi
echo

echo "[3/6] MinIO buckets (register reference + audit)"
if ! "$ROOT/scripts/init-minio.sh"; then
  echo "FAIL  init-minio — see docs/RUN.md §4.3"
  exit 1
fi
echo

echo "[4/6] GET /health"
health_json="$(curl -sf "$BASE_URL/health")" || {
  echo "FAIL  GET /health — is the app container up?"
  exit 1
}
echo "$health_json"
check "health success=true" python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if d.get('success') and d.get('data',{}).get('status')=='ok' else 1)" <<< "$health_json"
device="$(python3 -c "import json,sys; print(json.load(sys.stdin)['data']['device'])" <<< "$health_json")"
check "health device cpu" test "$device" = "cpu"
echo "  device=$device"
echo

echo "[5/6] POST /drivers/register (seed D001 reference for verify)"
if compose ps --status running --format '{{.Service}}' 2>/dev/null | grep -q '^postgres$'; then
  compose exec -T postgres psql -U "${POSTGRES_USER:-faceverify}" -d "${POSTGRES_DB:-faceverify_db}" \
    -c "DELETE FROM drivers WHERE driver_id='D001';" >/dev/null 2>&1 || true
fi
register_json="$(curl -sf -X POST "$BASE_URL/drivers/register" \
  -H "X-API-Key: $API_KEY" \
  -F "driver_id=D001" \
  -F "full_name=Docker Smoke Driver" \
  -F "image=@${FIXTURE};type=image/jpeg")" || {
  echo "FAIL  POST /drivers/register"
  exit 1
}
echo "$register_json"
check "register seed response" python3 -c "
import json, sys
d = json.load(sys.stdin)
sys.exit(0 if d.get('success') is True else 1)
" <<< "$register_json"
echo

echo "[6/6] POST /verify (full pipeline)"
if [[ ! -f "$FIXTURE" ]]; then
  echo "FAIL  missing fixture $FIXTURE"
  exit 1
fi

verify_json="$(curl -sf -X POST "$BASE_URL/verify" \
  -H "X-API-Key: $API_KEY" \
  -F "driver_id=D001" \
  -F "image=@${FIXTURE};type=image/jpeg")" || {
  echo "FAIL  POST /verify"
  exit 1
}
echo "$verify_json"
check "verify pipeline response" python3 -c "
import json, sys
d = json.load(sys.stdin)
data = d.get('data') or {}
ok = data.get('driver_id') == 'D001' and (
    (
        d.get('success') is True
        and data.get('final_result') == 'verified'
        and isinstance(data.get('similarity_score'), (int, float))
        and data.get('similarity_score', 0) >= 0.25
    )
    or (
        d.get('success') is False
        and (d.get('error') or {}).get('code') == 'SPOOF_DETECTED'
    )
)
sys.exit(0 if ok else 1)
" <<< "$verify_json"

echo
if [[ "$fail" -gt 0 ]]; then
  echo "FAILED: $fail check(s) failed, $pass passed"
  exit 1
fi
echo "All checks passed ($pass). Phase 1 Docker smoke OK."
