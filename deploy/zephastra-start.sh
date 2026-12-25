#!/usr/bin/env bash
# User systemd startup for previously deployed containers. Never initialize storage.
set -euo pipefail
start() {
  if [[ $(podman inspect --format '{{.State.Status}}' "$1") != running ]]; then
    podman start "$1"
  fi
}
if podman container exists testos_postgres_1 &&
   [[ $(podman inspect --format '{{.State.Status}}' testos_postgres_1) == running ]]; then
  echo 'Legacy database is running. Refusing a second writer.' >&2
  exit 1
fi
podman network exists zephastra_testos_ingress
start zephastra_testos_db
for ((i=0;i<30;i++)); do
  if podman exec zephastra_testos_db pg_isready -U testos -d testos >/dev/null 2>&1; then break; fi
  sleep 2
done
podman exec zephastra_testos_db pg_isready -U testos -d testos
start zephastra_testos_api
start zephastra_testos_web
start zephastra_testos_worker
