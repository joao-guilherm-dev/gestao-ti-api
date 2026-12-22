from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app import sla
from app.deps import DbSession, StaffUser
from app.models import Asset, Ticket, User, utcnow
from app.routers.tickets import is_overdue
from app.schemas import Dashboard

router = APIRouter(tags=["painel"])


@router.get("/dashboard", response_model=Dashboard)
def dashboard(_: StaffUser, db: DbSession):
    def contar(coluna, *filtros):
        stmt = select(coluna, func.count()).where(*filtros).group_by(coluna)
        return {k: n for k, n in db.execute(stmt)}

    abertos = Ticket.status.in_(sla.OPEN)
    por_tecnico = db.execute(
        select(func.coalesce(User.username, "sem responsável"), func.count())
        .select_from(Ticket)
        .outerjoin(User, Ticket.assignee_id == User.id)
        .where(abertos)
        .group_by(User.username)
    )
    resolvidos = db.execute(
        select(
            Ticket.created_at, Ticket.resolved_at, Ticket.resolution_due, Ticket.paused_seconds
        ).where(Ticket.resolved_at >= utcnow() - timedelta(days=30))
    ).all()
    n = len(resolvidos)
    no_prazo = sum(r.resolved_at <= r.resolution_due for r in resolvidos)
    segundos = sum(
        (r.resolved_at - r.created_at).total_seconds() - r.paused_seconds for r in resolvidos
    )
    return Dashboard(
        tickets_by_status=contar(Ticket.status),
        open_by_priority=contar(Ticket.priority, abertos),
        open_by_technician={k: v for k, v in por_tecnico},
        overdue=db.scalar(select(func.count()).select_from(Ticket).where(is_overdue())),
        resolved_30d=n,
        sla_compliance_30d=round(100 * no_prazo / n, 1) if n else None,
        avg_resolution_hours_30d=round(segundos / n / 3600, 1) if n else None,
        assets_by_status=contar(Asset.status),
    )
