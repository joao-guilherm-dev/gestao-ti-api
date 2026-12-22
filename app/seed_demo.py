"""Dados fictícios para demonstração: `python -m app.seed_demo` (nunca em produção)."""

import random
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.config import Settings, get_settings
from app.database import make_engine
from app.models import Asset, Ticket, TicketEvent, User, utcnow
from app.security import hash_password

PESSOAS = [
    ("ana.demo", "Ana Demo", "tecnico"),
    ("bruno.demo", "Bruno Demo", "tecnico"),
    ("carla.demo", "Carla Demo", "usuario"),
    ("diego.demo", "Diego Demo", "usuario"),
    ("elisa.demo", "Elisa Demo", "usuario"),
]
PROBLEMAS = [
    ("Impressora do financeiro não imprime", "impressora", "media"),
    ("Sem acesso à pasta compartilhada", "acesso", "alta"),
    ("Notebook muito lento", "hardware", "baixa"),
    ("Internet caiu no 2º andar", "rede", "critica"),
    ("Outlook pede senha toda hora", "email", "media"),
    ("Instalar leitor de PDF", "software", "baixa"),
    ("VPN não conecta", "rede", "alta"),
    ("Conta bloqueada no AD", "acesso", "alta"),
]
ATIVOS = ["notebook", "desktop", "impressora", "rede", "servidor", "celular"]


def seed(session_factory, settings: Settings) -> str:
    if settings.is_production:
        raise SystemExit("Recusado: ENVIRONMENT=production")
    rng = random.Random(42)
    agora = utcnow()
    senha = secrets.token_urlsafe(10)
    with session_factory() as db:
        if db.scalar(select(func.count()).select_from(Ticket)):
            raise SystemExit("Recusado: já existem chamados neste banco")
        hash_ = hash_password(senha, settings.pbkdf2_iterations)
        pessoas = [
            User(username=u, email=f"{u}@example.com", full_name=n, role=r, password_hash=hash_)
            for u, n, r in PESSOAS
        ]
        db.add_all(pessoas)
        db.flush()
        tecnicos, usuarios = pessoas[:2], pessoas[2:]

        for i in range(24):
            tipo = ATIVOS[i % len(ATIVOS)]
            status = rng.choice(["em_uso", "em_uso", "em_uso", "em_estoque", "manutencao"])
            dono = rng.choice(usuarios).id if status == "em_uso" else None
            db.add(
                Asset(
                    tag=f"TI-{i + 1:03}",
                    name=f"{tipo.capitalize()} {i + 1:02}",
                    type=tipo,
                    status=status,
                    assigned_to_id=dono,
                )
            )

        for i in range(40):
            titulo, categoria, prioridade = rng.choice(PROBLEMAS)
            aberto = i >= 28
            criado = agora - timedelta(hours=rng.uniform(0.2, 12) if aberto else 48 + 14 * i)
            t = Ticket(
                title=titulo,
                description="Chamado fictício de demonstração.",
                category=categoria,
                priority=prioridade,
                status="aberto",
                requester_id=rng.choice(usuarios).id,
                created_at=criado,
                paused_seconds=0,
            )
            t.recalc_sla()
            if not aberto or rng.random() < 0.6:
                t.assignee_id = rng.choice(tecnicos).id
                t.first_response_at = min(agora, criado + timedelta(minutes=rng.uniform(5, 50)))
                t.status = "em_andamento"
            if not aberto:
                prazo = t.resolution_due - criado
                t.resolved_at = t.clock_stopped_at = criado + prazo * rng.uniform(0.2, 1.12)
                t.status = "fechado"
            db.add(t)
            db.flush()
            db.add(
                TicketEvent(
                    ticket_id=t.id,
                    actor_id=t.requester_id,
                    field="status",
                    new="aberto",
                    created_at=criado,
                )
            )
        db.commit()
    return senha


if __name__ == "__main__":
    cfg = get_settings()
    senha_demo = seed(sessionmaker(bind=make_engine(cfg.database_url)), cfg)
    print(f"Dados criados. Entre em /painel como ana.demo com a senha: {senha_demo}")
