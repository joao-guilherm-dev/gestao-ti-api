#!/usr/bin/env bash
# Deploy por "pull": baixa a imagem publicada pelo CI, troca a API e volta
# para a versão anterior se a nova não ficar saudável. Feito para rodar no cron.
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>.deploy.lock
flock -n 9 || { echo "Já existe um deploy em andamento."; exit 0; }

compose=(docker compose --env-file .env.prod -f docker-compose.prod.yml)
image="$(sed -n 's/^API_IMAGE=//p' .env.prod)"
[[ -n "$image" ]] || { echo "API_IMAGE vazio no .env.prod" >&2; exit 1; }

current=""
container="$("${compose[@]}" ps -q api)"
if [[ -n "$container" ]]; then
  current="$(docker inspect -f '{{.Image}}' "$container")"
  docker tag "$current" gestao-ti-api:rollback # evita que um prune apague a versão atual
fi

docker pull -q "$image" >/dev/null
new="$(docker image inspect -f '{{.Id}}' "$image")"

if [[ "$new" == "$current" ]]; then
  echo "Já está na última versão."
  exit 0
fi
if [[ -f .deploy-failed && "$(cat .deploy-failed)" == "$new" ]]; then
  echo "Esta versão já falhou antes; aguardando uma nova. (rm .deploy-failed para tentar de novo)"
  exit 0
fi

echo "Atualizando para $new"
if "${compose[@]}" up -d --no-build --wait --wait-timeout 90; then
  rm -f .deploy-failed
  echo "Deploy ok."
  exit 0
fi

echo "$new" > .deploy-failed
if [[ -z "$current" ]]; then
  echo "Primeiro deploy falhou. Veja: docker compose logs api" >&2
  exit 1
fi
echo "Versão nova não ficou saudável: voltando para a anterior." >&2
docker tag gestao-ti-api:rollback "$image"
"${compose[@]}" up -d --no-build --wait --wait-timeout 90
echo "Rollback concluído." >&2
exit 1
