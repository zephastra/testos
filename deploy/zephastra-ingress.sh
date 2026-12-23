#!/usr/bin/env bash
# Run from the TestOS deployment directory after attaching the proxy through Compose.
set -euo pipefail
umask 077
cd "$HOME/deploy/testos"
conf="$HOME/deploy/nginx/conf.d/testos.conf"
dns=$(podman network inspect zephastra_testos_ingress --format '{{range .Subnets}}{{.Gateway}}{{end}}')
[[ "$dns" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]
podman exec zephastra_nginx nslookup zephastra-testos-web "$dns" >/dev/null
podman exec zephastra_nginx wget -qO- http://zephastra-testos-web:3000/api/health | grep -q '"status":"ok"'
next=$(mktemp "$conf.next.XXXXXX")
trap 'rm -f -- "$next"' EXIT
sed "s/PODMAN_DNS/$dns/" testos.nginx.conf > "$next"
grep -Fq 'set $testos_backend zephastra-testos-web:3000;' "$next"
grep -Fq 'location ^~ /registry/' "$next"
if cmp -s "$conf" "$next"; then
  podman exec zephastra_nginx nginx -t
  exit 0
fi
mkdir -p backups
old=$(mktemp backups/testos-ingress.XXXXXX)
if [[ -f "$conf" ]]; then cp -p "$conf" "$old"; fi
reload() {
  podman exec zephastra_nginx nginx -t && podman exec zephastra_nginx nginx -s reload
}
rollback() {
  if [[ -s "$old" ]]; then cp -p "$old" "$conf"; else mv "$conf" "$old.disabled"; fi
  reload
}
chmod 644 "$next"
mv "$next" "$conf"
trap rollback ERR
reload
for path in /api/health /favicon.svg /registry/index.json; do
  curl --resolve testos.zephastra.com:443:127.0.0.1 --retry 3 --retry-all-errors \
    --max-time 10 -fsS "https://testos.zephastra.com$path" -o /dev/null
done
trap - ERR
