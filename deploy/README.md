# Produção

```
navegador ──HTTPS──> nginx ──> api ──> db (PostgreSQL)
                                        ▲
                                     backup (diário)
```

Só o Nginx publica portas. O banco fica numa rede interna, sem acesso à internet.

## Subir (WSL2 ou servidor Linux)

```bash
./deploy/setup.sh
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build --wait
```

Abra https://localhost:8443/painel. O aviso do navegador é esperado: o certificado é
autoassinado. Usuário `admin`, senha em `ADMIN_PASSWORD` no `.env.prod`.

Para encurtar os comandos: `alias prod='docker compose --env-file .env.prod -f docker-compose.prod.yml'`

## Deploy automático

O CI publica a imagem no GHCR e a máquina **busca** a versão nova. Assim não é preciso abrir
SSH nem usar runner próprio, que é arriscado em repositório público.

```bash
crontab -e
*/5 * * * * /caminho/gestao-ti-api/deploy/deploy.sh >> /tmp/gestao-ti-deploy.log 2>&1
```

Na primeira publicação, deixe o pacote público em *Packages → gestao-ti-api → Package settings*,
ou faça `docker login ghcr.io` na máquina.

Se a versão nova não ficar saudável em 90 s, o script volta para a anterior e não tenta a mesma
de novo. O rollback troca a imagem, **não o banco**: cada migração precisa funcionar também com a
versão anterior do código (primeiro adicione a coluna, só remova a antiga no deploy seguinte).

O script atualiza só a imagem. Se mudar o compose ou o Nginx, rode `git pull` e `up -d` à mão.
No WSL, o cron só roda enquanto o WSL está aberto.

## Backup e restore

Backup ao subir e a cada 24 h em `backups/`, com 7 dias de retenção. Ficam na mesma máquina:
**copie para outro lugar** se os dados importarem.

```bash
prod exec backup sh /scripts/backup.sh once      # backup agora
sudo ls backups/
./deploy/restore.sh gestao_ti_AAAAMMDDTHHMMSSZ.dump
```

## Servidor com domínio

1. No `.env.prod`: `BIND_ADDR=0.0.0.0`, `HTTP_PORT=80`, `HTTPS_PORT=443`.
2. Troque `deploy/certs/server.crt` e `server.key` por um certificado válido (ex.: Let's Encrypt).
3. Ative o HSTS em `deploy/nginx/default.conf.template` e reinicie o Nginx.
