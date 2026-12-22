# Single-host deployment

Use a dedicated Linux host with Docker Compose 2.24.4 or newer. Reserve a DNS hostname, point it at the host, and allow inbound TCP 80 and 443 for Caddy. Size CPU, RAM and disk on staging using the same embedding and reranking models as production. Allow outbound access for model downloads, discovery, SMTP and the configured LLM providers.

## Configuration and release

Check out the reviewed commit on the server. From the repository root:

```sh
umask 077
cp .env.example .env.production
```

Set PUBLIC_HOST to the bare hostname and FRONTEND_URL to its HTTPS origin. Generate independent credentials for PostgreSQL, JWT, Grafana and SEARXNG_SECRET. Configure both database URLs with the chosen password, URL-encoded in the DSNs, and use postgres:5432 for the container connection. Supply working mail settings and provider credentials. Leave demo credentials empty on the public host. Keep the environment file in a protected location and back it up separately.

By default the server uses an external OpenAI-compatible judge. Configure JUDGE_BASE_URL, JUDGE_MODEL and JUDGE_API_KEY. For the bundled judge, install NVIDIA Container Toolkit, supply the GGUF referenced by docker-compose.yml and export COMPOSE_PROFILES=local-judge before release. Keep the project name stable across releases; production volumes are separate from the local demo volumes.

```sh
sh deploy/release.sh
```

The script builds both application images tagged with the Git revision, checks configuration, stops application writers and starts the stack. Alembic must finish before the API and worker start. Schedule downtime and take a backup before schema changes. On failure inspect the migrate, app and worker logs before reopening traffic. An older image can only serve a compatible schema.

For operator commands in the same shell:

```sh
export RELEASE_TAG="$(git rev-parse HEAD)"
dc() { docker compose --env-file .env.production -f docker-compose.yml -f compose.production.yml "$@"; }
dc ps -a
dc logs --tail=100 migrate worker
```

Grafana is bound to server loopback port 13001; use an SSH tunnel. Phoenix and Prometheus use the internal network. Alloy has access to the Docker socket; restrict host administration to trusted operators.

## Acceptance on isolated staging

Use a separate host and credentials. Set demo seed credentials only on staging, then run:

```sh
dc exec -T app python -m scripts.seed_demo
dc exec -T app python -m scripts.smoke_demo
```

Also visit the HTTPS origin, verify signup and email delivery, sign in and export the bundle through the browser. Check indexing and retrieval after restart. The internal smoke command does not exercise TLS or the browser. Confirm worker jobs reach terminal states and that repeated submissions do not duplicate indexed sources before enabling automated retries.

## Backup and recovery rehearsal

This procedure takes downtime. Keep a copy of the release revision, actual image digests, environment file and judge model independent of the data archive. Preserve monitoring and Caddy volumes separately if their history or certificate state must be retained.

```sh
dc stop gateway frontend worker app
dc stop
sh deploy/data-backup.sh backup /srv/backups/agenthub-001
dc up -d --wait
```

Copy the completed archive and checksums to protected off-host storage. Restore on a separate host with the same release, compatible database images, distinct hostname and credentials matching the restored database. Build app and frontend, run `dc create postgres redis qdrant` to provision empty volumes, then run `sh deploy/data-backup.sh restore /srv/backups/agenthub-001` and `sh deploy/release.sh`. Restore requires empty targets. Validate a pre-existing account, a known indexed source and a saved bundle export. Record recovery duration and backup timestamp. Rehearse this before accepting public users.

## GitHub Actions CI/CD

Pull requests to the repository run frontend lint and Vitest, then build both Linux images (the frontend build includes TypeScript checking). CI migrates an empty PostgreSQL database and runs the backend unit suite against a separate disposable test database. The database fixture can recreate the public schema. Keep the test DSN restricted to the CI database.

On push to main or manual dispatch on main, successful checks publish the same two images to GHCR under the commit SHA. Production delivery uses the digests returned by the registry. A release checks the API through the frontend proxy and verifies the worker heartbeat. A failed migration or health check marks the deployment failed. Inspect the release logs and use the backup and recovery procedure above before reverting an incompatible schema.

### One-time setup

1. Protect main and require the frontend and images jobs to pass before merging. Enable Actions and permit this workflow to publish packages to GHCR.
2. Prepare a dedicated Linux release host using the instructions above. Clone the repository into /srv/agenthub, configure .env.production there, and grant the deployment user access to Docker and read access to the repository. For private images, authenticate the server's Docker client to GHCR with a read-only package credential. Allow SSH from the deployment runner.
3. Create the GitHub environment named production. Set its variables DEPLOY_HOST and DEPLOY_USER and secrets DEPLOY_SSH_KEY and DEPLOY_KNOWN_HOSTS. Install the matching public key on the host. Verify the host key fingerprint with the server administrator before saving its known_hosts entry. Restrict the environment to main and configure required reviewers if releases need approval.
4. Set the **repository variable** PRODUCTION_CD_ENABLED to true when the host is ready. Until then, main builds and publishes the images and the deploy job is skipped. Trigger the first deployment with Run workflow on main, then inspect the environment deployment log.

The production runner connects on SSH port 22. The remote checkout must have no tracked edits. Keep production configuration and backups on the server. For local GPU inference set COMPOSE_PROFILES=local-judge in the server's .env.production as the non-interactive SSH session may not load shell profile exports.
