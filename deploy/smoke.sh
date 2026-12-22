#!/usr/bin/env bash
# Teste de ponta a ponta da stack no ar. Usado no CI. NÃO rode com dados reais: faz um restore.
set -euo pipefail
cd "$(dirname "$0")/.."
var() { sed -n "s/^$1=//p" .env.prod; }
https="https://localhost:$(var HTTPS_PORT)"
http="http://localhost:$(var HTTP_PORT)"
compose=(docker compose --env-file .env.prod -f docker-compose.prod.yml)
code() { curl -sk -o /dev/null -w '%{http_code}' "$@"; }
entrar() { curl -skf "$https/auth/login" --data-urlencode username=admin --data-urlencode "password=$1"; }

[[ "$(code "$http/ready")" == 301 ]] || { echo "HTTP não redireciona"; exit 1; }
[[ "$(code "$https/ready")" == 200 ]] || { echo "API não está pronta"; exit 1; }
token="$(entrar "$(var ADMIN_PASSWORD)" | sed 's/.*"access_token":"\([^"]*\)".*/\1/')"
auth=(-H "Authorization: Bearer $token")
novo() { curl -skf "${auth[@]}" -H 'Content-Type: application/json' "$https/tickets" \
  -d '{"title":"Teste de fumaça","description":"criado pelo smoke.sh"}' >/dev/null; }
total() { curl -skf "${auth[@]}" "$https/tickets" | sed 's/.*"total":\([0-9]*\).*/\1/'; }
echo "ok: HTTPS e login"

antes="$(total)"
"${compose[@]}" exec -T backup sh /scripts/backup.sh once
arquivo="$("${compose[@]}" exec -T backup sh -c 'ls -t /backups/*.dump | head -1' | tr -d '\r')"
novo
[[ "$(total)" == $((antes + 1)) ]]
./deploy/restore.sh "$arquivo" --yes
for _ in $(seq 30); do [[ "$(code "$https/ready")" == 200 ]] && break; sleep 1; done
[[ "$(total)" == "$antes" ]] || { echo "Restore não voltou os dados"; exit 1; }
echo "ok: backup e restore"

limitado=0
for _ in $(seq 12); do
  [[ "$(code "$https/auth/login" -d 'username=ninguem&password=errada')" == 429 ]] && limitado=1
done
[[ "$limitado" == 1 ]] || { echo "Rate limit do login não atuou"; exit 1; }
echo "ok: rate limit"
