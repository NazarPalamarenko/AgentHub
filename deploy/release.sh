#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export RELEASE_TAG="$(git rev-parse --verify HEAD)"
dc() { docker compose --env-file .env.production -f docker-compose.yml -f compose.production.yml "$@"; }
dc config --quiet
case "$#" in
  0) dc build app frontend ;;
  2)
    for ref in "$1" "$2"; do
      case "$ref" in ghcr.io/*@sha256:*) ;; *) echo "Expected image digest" >&2; exit 1 ;; esac
      docker pull "$ref"
    done
    docker tag "$1" "agenthub-backend:$RELEASE_TAG"
    docker tag "$2" "agenthub-frontend:$RELEASE_TAG"
    ;;
  *) echo "Usage: sh deploy/release.sh [BACKEND_DIGEST FRONTEND_DIGEST]" >&2; exit 2 ;;
esac
dc run --rm --no-deps migrate python -m scripts.production_preflight
dc stop gateway worker app
dc up -d --no-build --wait --wait-timeout 600
dc exec -T worker arq --check src.worker.healthcheck.HealthCheckSettings
dc exec -T frontend wget -q -O /dev/null http://127.0.0.1/api/ready
