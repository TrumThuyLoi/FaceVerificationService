#!/usr/bin/env bash
# Clean Docker image rebuild for app service (PLAN 10.4 — docs/RUN.md §8).
#
# Usage:
#   ./scripts/docker-build-clean.sh
#   COMPOSE_FILE=docker-compose.yml ./scripts/docker-build-clean.sh   # production overlay only
#
# Drops Docker layer cache for app; pip cache mount may still reuse wheels locally.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

COMPOSE_FILES="${COMPOSE_FILE:-docker-compose.yml:docker-compose.dev.yml}"
UP_AFTER="${UP_AFTER:-1}"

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

echo "== Docker clean build (PLAN 10.4) =="
echo "Compose: $COMPOSE_FILES"
echo

export DOCKER_BUILDKIT=1
compose build --no-cache app

if [[ "$UP_AFTER" == "1" ]]; then
  compose up -d app
  echo
  echo "App restarted. Next steps (if fresh DB):"
  echo "  compose exec app alembic upgrade head"
  echo "  ./scripts/init-minio.sh"
fi

echo
echo "OK  clean build complete"
