# API de Gestão de TI

[![CI](https://github.com/joao-guilherm-dev/gestao-ti-api/actions/workflows/ci.yml/badge.svg)](https://github.com/joao-guilherm-dev/gestao-ti-api/actions/workflows/ci.yml)
[![Segurança](https://github.com/joao-guilherm-dev/gestao-ti-api/actions/workflows/security.yml/badge.svg)](https://github.com/joao-guilherm-dev/gestao-ti-api/actions/workflows/security.yml)

API REST para uma equipe de suporte: **chamados com SLA**, **inventário de ativos** e **usuários
com perfis de acesso**, com painel web e stack de produção (Nginx, HTTPS, PostgreSQL e backup).

![Painel com dados fictícios](docs/painel.png)

**Stack:** Python · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL · Docker · Nginx · GitHub Actions

## Rodar em desenvolvimento

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m app.migrate        # cria as tabelas (SQLite)
python -m app.seed_demo      # opcional: dados fictícios; mostra a senha do usuário demo
ADMIN_PASSWORD=Admin1234 uvicorn app.main:app --reload
```

- Painel: http://localhost:8000/painel
- Documentação interativa: http://localhost:8000/docs

Com PostgreSQL em vez de SQLite: `docker compose up --build`.

## Como o SLA funciona

| Prioridade | Primeira resposta | Solução |
|---|---|---|
| crítica | 1 h | 4 h |
| alta | 4 h | 8 h |
| média | 8 h | 24 h |
| baixa | 24 h | 72 h |

Os prazos são em tempo corrido (24x7) e ficam em `app/sla.py`.

- **`aguardando` pausa o relógio.** Quando o solicitante responde, o chamado volta sozinho para
  `em_andamento` e o tempo parado é descontado.
- **Reabrir** desconta o tempo em que o chamado ficou resolvido.
- **Fechar não apaga atraso:** vale o resultado do momento da solução.
- Comentário interno da equipe não conta como primeira resposta.

```
aberto ──> em_andamento <──> aguardando
                │  ▲              │
                ▼  │ (reabrir)    │
             resolvido <──────────┘
                │
                ▼
             fechado (final)
```

## Perfis

| | usuario | tecnico | admin |
|---|---|---|---|
| Abrir e acompanhar os próprios chamados | ✔ | ✔ | ✔ |
| Fechar ou reabrir o próprio chamado resolvido | ✔ | ✔ | ✔ |
| Ver todos os chamados, triar, atender | | ✔ | ✔ |
| Cadastrar e movimentar ativos, ver o painel | só os seus ativos | ✔ | ✔ |
| Gerenciar usuários, excluir ativos | | | ✔ |

## Endpoints principais

| Método | Rota | O que faz |
|---|---|---|
| POST | `/auth/register` · `/auth/login` | cadastro público e login (JWT) |
| GET / PATCH | `/users/me` | próprio perfil |
| GET / POST / PATCH / DELETE | `/users` | gestão de usuários |
| GET / POST | `/tickets` | listar (filtros `q`, `status`, `priority`, `overdue`) e abrir |
| PATCH | `/tickets/{id}` | triagem: prioridade, categoria, responsável, ativo |
| POST | `/tickets/{id}/status` | mudar o status |
| GET / POST | `/tickets/{id}/comments` | comentários públicos e internos |
| GET | `/tickets/{id}/history` | quem mudou o quê e quando |
| GET / POST / PATCH / DELETE | `/assets` | inventário |
| POST | `/assets/{id}/move` | entrega, devolução, manutenção, baixa |
| GET | `/dashboard` | indicadores |
| GET | `/health` · `/ready` | saúde da API e do banco |

## Produção

`docker-compose.prod.yml` sobe Nginx (HTTPS e rate limit), API, PostgreSQL e backup diário.
Guia completo em [deploy/README.md](deploy/README.md).

```bash
./deploy/setup.sh   # gera segredos e certificado
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build --wait
```

A cada push na `main`, o CI roda lint, testes em SQLite e PostgreSQL e auditoria de dependências,
sobe a stack de produção inteira, testa HTTPS, login, backup e restore, e só então publica a imagem.

## Segurança

- Senhas em PBKDF2-SHA256 com salt; bloqueio de conta após 5 erros; trocar a senha invalida os tokens
- Chamado de outra pessoa responde 404, para não revelar que existe
- Logs e trilha de auditoria em JSON com `X-Request-ID`, sem senhas
- Container sem root, sistema de arquivos somente leitura, banco sem porta exposta

### Varredura automática

A cada push e PR, e toda segunda-feira (`.github/workflows/security.yml`):

| Ferramenta | O que procura | Reprova o CI quando |
|---|---|---|
| Gitleaks | senhas e chaves no código e em todo o histórico | encontra qualquer uma |
| Semgrep | falhas no código, no Dockerfile e nos workflows | a severidade é ERROR |
| Trivy | vulnerabilidades na imagem e no Dockerfile | é alta ou crítica e já tem correção |

O restante aparece na aba *Security* sem travar o CI. As Actions são fixadas por commit, e os
scanners, por versão e checksum.

## Próximos passos

SLA em horário comercial, anexos nos chamados e notificação por e-mail.
