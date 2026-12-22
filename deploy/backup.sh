#!/bin/sh
# Roda dentro do container "backup". Uso: backup.sh once | loop
set -eu
umask 077
DIR="${BACKUP_DIR:-/backups}"

backup() {
  file="$DIR/gestao_ti_$(date -u +%Y%m%dT%H%M%SZ).dump"
  # Dois backups no mesmo segundo teriam o mesmo nome: nunca sobrescreve.
  while [ -e "$file" ]; do
    sleep 1
    file="$DIR/gestao_ti_$(date -u +%Y%m%dT%H%M%SZ).dump"
  done
  # Só ganha o nome final se o dump terminar e puder ser lido.
  if pg_dump -Fc -f "$file.tmp" && pg_restore --list "$file.tmp" >/dev/null; then
    mv "$file.tmp" "$file"
    echo "backup ok: $file"
    # Só apaga os antigos depois de um backup novo válido.
    find "$DIR" -name 'gestao_ti_*.dump' -mtime "+${BACKUP_KEEP_DAYS:-7}" -delete
  else
    rm -f "$file.tmp"
    echo "backup FALHOU" >&2
    return 1
  fi
}

case "${1:-}" in
  once) backup ;;
  loop) while true; do backup || true; sleep "${BACKUP_INTERVAL_SECONDS:-86400}"; done ;;
  *) echo "uso: $0 once|loop" >&2; exit 2 ;;
esac
