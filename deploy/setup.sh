#!/usr/bin/env bash
# Primeira configuração: gera .env.prod (segredos aleatórios) e certificado autoassinado.
# Pode rodar de novo: não sobrescreve o que já existe.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

if [[ ! -f .env.prod ]]; then
  sed -e "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 32)|" \
      -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" \
      -e "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=Adm1$(openssl rand -hex 10)|" \
      .env.prod.example > .env.prod
  echo "Criado .env.prod (a senha do admin está em ADMIN_PASSWORD)"
fi

mkdir -p deploy/certs backups
if [[ ! -f deploy/certs/server.crt ]]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=localhost" \
    -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
    -keyout deploy/certs/server.key -out deploy/certs/server.crt 2>/dev/null
  echo "Criado certificado autoassinado em deploy/certs/"
fi
