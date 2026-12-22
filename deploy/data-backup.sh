#!/bin/sh
# Offline snapshot or restore of the three authoritative data volumes on Linux.
set -eu
umask 077
mode=${1:?use backup or restore}
archive=${2:?absolute backup directory required}
case "$archive" in /*) ;; *) exit 2 ;; esac
project=${COMPOSE_PROJECT_NAME:-agenthub-prod}
volumes="postgres_data redis_data qdrant_data"
case "$mode" in
  backup) mkdir -m 700 "$archive" ;;
  restore) (cd "$archive" && sha256sum -c SHA256SUMS) ;;
  *) exit 2 ;;
esac
for name in $volumes; do
    volume="${project}_${name}"
    docker volume inspect "$volume" >/dev/null
    running=$(docker ps -q --filter "volume=$volume")
    if [ -n "$running" ]; then echo "Stop the stack before copying $volume" >&2; exit 1; fi
    if [ "$mode" = restore ]; then
        docker run --rm -v "$volume:/data:ro" alpine:3.22 sh -ec 'test -z "$(ls -A /data)"'
    fi
done
for name in $volumes; do
    volume="${project}_${name}"
    if [ "$mode" = backup ]; then
        docker run --rm -v "$volume:/data:ro" alpine:3.22 tar czf - -C /data . > "$archive/$name.tgz"
    else
        docker run --rm -i -v "$volume:/data" alpine:3.22 tar xzpf - -C /data < "$archive/$name.tgz"
    fi
done
if [ "$mode" = backup ]; then
    (cd "$archive" && sha256sum postgres_data.tgz redis_data.tgz qdrant_data.tgz > SHA256SUMS)
fi
