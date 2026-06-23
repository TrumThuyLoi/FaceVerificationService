#!/usr/bin/env bash
# Seed a demo driver pair via POST /demo/api/signup (demo_users + drivers).
#
# Usage (stack up, models available, alembic migrated, MinIO buckets ready, DEMO_UI_ENABLED=true):
#   ./scripts/init-minio.sh
#   ./scripts/seed_sample_driver.sh
#
# Env:
#   BASE_URL          default http://localhost:8000
#   DRIVER_ID         default D0001 (CFBD model)
#   DRIVER_FULL_NAME  default "Sample Driver"
#   SEED_IMAGE        default tests/fixtures/images/verify_face.jpg
#   FORCE=1           purge existing demo pair before seed

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BASE_URL="${BASE_URL:-http://localhost:8000}"
DRIVER_ID="${DRIVER_ID:-D0001}"
DRIVER_FULL_NAME="${DRIVER_FULL_NAME:-Sample Driver}"
SEED_IMAGE="${SEED_IMAGE:-${ROOT}/tests/fixtures/images/verify_face.jpg}"

if [[ ! -f "$SEED_IMAGE" ]]; then
  echo "ERROR: seed image not found: $SEED_IMAGE" >&2
  echo "  Run: python scripts/generate_test_fixtures.py (needs data/CFBD/)" >&2
  exit 1
fi

echo "== Seed demo driver pair (signup gộp) =="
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
  echo "FORCE=1 — purging existing demo pair $DRIVER_ID"
  PYTHONPATH=. python scripts/demo_pair.py purge --id "$DRIVER_ID" || true
fi

if ! PYTHONPATH=. python scripts/demo_pair.py seed \
  --id "$DRIVER_ID" \
  --full-name "$DRIVER_FULL_NAME" \
  --image "$SEED_IMAGE" \
  --base-url "$BASE_URL"; then
  echo "ERROR: demo pair seed failed (DEMO_UI_ENABLED=true?)" >&2
  exit 1
fi
