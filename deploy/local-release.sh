#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export RELEASE_TAG="$(git rev-parse --verify HEAD)"
export COMPOSE_PROFILES=
unset COMPOSE_FILE COMPOSE_ENV_FILES COMPOSE_PROJECT_NAME
export STAGING_ENV_FILE="${STAGING_ENV_FILE:-.env.staging}"
dc() { docker compose -p agenthub-local --env-file "$STAGING_ENV_FILE" -f docker-compose.yml -f compose.local-cd.yml "$@"; }

test "$#" -eq 2 || { echo "Usage: sh deploy/local-release.sh BACKEND_DIGEST FRONTEND_DIGEST" >&2; exit 2; }
for ref in "$1" "$2"; do
  printf '%s\n' "$ref" | grep -Eq '^ghcr\.io/[a-z0-9._/-]+@sha256:[a-f0-9]{64}$' || {
    echo "Expected an immutable GHCR image digest" >&2; exit 2;
  }
done
test -f "$STAGING_ENV_FILE" || { echo "Run python3 deploy/init-local-env.py and configure .env.staging first" >&2; exit 1; }
if grep -Eq '^[A-Z_]+=[^#]*CHANGE_ME' "$STAGING_ENV_FILE"; then
  echo "Configure remaining CHANGE_ME values in .env.staging before deployment" >&2
  exit 1
fi
dc config --quiet
docker pull "$1"
docker pull "$2"
docker tag "$1" "agenthub-backend:$RELEASE_TAG"
docker tag "$2" "agenthub-frontend:$RELEASE_TAG"
dc run --rm --no-deps migrate python -m scripts.production_preflight

# Stop writers before changing the schema. Re-run migrations even for the same SHA.
dc stop frontend worker app
dc up -d --no-build --wait --wait-timeout 120 postgres redis qdrant mailpit searxng
dc run --rm --no-deps migrate alembic upgrade head
dc up -d --no-deps --no-build --wait --wait-timeout 900 app worker frontend
dc exec -T worker arq --check src.worker.healthcheck.HealthCheckSettings
curl --fail --silent --show-error --max-time 30 http://127.0.0.1:18080/ >/dev/null
curl --fail --silent --show-error --max-time 30 http://127.0.0.1:18080/api/ready >/dev/null
printf '%s\n' "$RELEASE_TAG" > .local-deployed-sha
echo "Local deployment passed: frontend, API readiness and worker heartbeat."
