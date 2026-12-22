#!/usr/bin/env bash
# Restaura um backup. ATENÇÃO: substitui os dados atuais.
# Uso: ./deploy/restore.sh gestao_ti_20261221T030000Z.dump [--yes]
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose --env-file .env.prod -f docker-compose.prod.yml)
[[ $# -ge 1 ]] || { echo "uso: $0 ARQUIVO.dump [--yes]" >&2; exit 2; }
file="$(basename "$1")"

"${compose[@]}" exec -T backup pg_restore --list "/backups/$file" >/dev/null \
  || { echo "Backup não encontrado ou inválido: $file" >&2; exit 1; }

if [[ "${2:-}" != "--yes" ]]; then
  read -rp "Isso SUBSTITUI os dados atuais por $file. Digite 'restaurar': " ok
  [[ "$ok" == "restaurar" ]] || { echo "Cancelado."; exit 1; }
fi

trap '"${compose[@]}" start api' EXIT
"${compose[@]}" stop api
# Cópia do estado atual (com a API já parada), para poder voltar atrás.
"${compose[@]}" exec -T backup sh /scripts/backup.sh once
# Transação única: ou restaura tudo, ou não muda nada.
"${compose[@]}" exec -T backup \
  pg_restore --clean --if-exists --no-owner --single-transaction -d gestao_ti "/backups/$file"
echo "Restaurado: $file"
