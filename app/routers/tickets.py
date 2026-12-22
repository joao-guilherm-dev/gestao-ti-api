from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select

from app import sla
from app.deps import CurrentUser, DbSession, StaffUser
from app.logging_config import audit
from app.models import Asset, Ticket, TicketComment, TicketEvent, User, utcnow
from app.schemas import (
    CommentCreate,
    CommentOut,
    EventOut,
    Priority,
    StatusChange,
    TicketCreate,
    TicketList,
    TicketOut,
    TicketStatus,
    TicketUpdate,
)

router = APIRouter(prefix="/tickets", tags=["chamados"])


def _is_staff(user: User) -> bool:
    return user.role in ("admin", "tecnico")


def _get_visible(db, ticket_id: int, user: User, lock: bool = False) -> Ticket:
    """404 (e não 403) para chamado alheio: não revela que o número existe."""
    ticket = db.get(Ticket, ticket_id, with_for_update=lock)
    if not ticket or not (_is_staff(user) or ticket.requester_id == user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chamado não encontrado")
    return ticket


def _check_asset(db, asset_id: int | None, user: User) -> None:
    if asset_id is None:
        return
    asset = db.get(Asset, asset_id)
    if not asset or not (_is_staff(user) or asset.assigned_to_id == user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ativo não encontrado")


def _event(db, ticket: Ticket, actor: User, field: str, old, new) -> None:
    db.add(
        TicketEvent(
            ticket_id=ticket.id,
            actor_id=actor.id,
            field=field,
            old=None if old is None else str(old),
            new=None if new is None else str(new),
        )
    )


def _apply_status(db, ticket: Ticket, new: str, actor: User, now: datetime) -> None:
    old = ticket.status
    if new not in sla.TRANSITIONS[old]:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Não é possível ir de '{old}' para '{new}'")

    # Fechar não mexe no relógio: o resultado do SLA é o do momento da resolução.
    if new != "fechado":
        if ticket.clock_stopped_at:
            ticket.paused_seconds += int((now - ticket.clock_stopped_at).total_seconds())
            ticket.recalc_sla()
        ticket.clock_stopped_at = now if new in sla.CLOCK_STOPPED else None
        ticket.resolved_at = now if new == "resolvido" else None

    if _is_staff(actor):
        ticket.first_response_at = ticket.first_response_at or now
        if ticket.assignee_id is None:
            ticket.assignee_id = actor.id
            _event(db, ticket, actor, "assignee_id", None, actor.id)
    ticket.status = new
    _event(db, ticket, actor, "status", old, new)


@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(data: TicketCreate, user: CurrentUser, db: DbSession):
    requester_id = user.id
    if data.requester_id not in (None, user.id):
        if not _is_staff(user):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Só a equipe de TI abre chamado em nome de outra pessoa"
            )
        requester = db.get(User, data.requester_id)
        if not requester or not requester.is_active:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitante não encontrado")
        requester_id = requester.id
    _check_asset(db, data.asset_id, user)

    ticket = Ticket(
        **data.model_dump(exclude={"requester_id"}),
        requester_id=requester_id,
        status="aberto",
        created_at=utcnow(),
        paused_seconds=0,
    )
    ticket.recalc_sla()
    db.add(ticket)
    db.flush()
    _event(db, ticket, user, "status", None, "aberto")
    db.commit()
    audit("ticket_created", ticket_id=ticket.id, actor_id=user.id, priority=ticket.priority)
    return ticket


@router.get("", response_model=TicketList)
def list_tickets(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str | None, Query(description="Busca no título e na descrição")] = None,
    status_: Annotated[TicketStatus | None, Query(alias="status")] = None,
    priority: Priority | None = None,
    assignee_id: int | None = None,
    overdue: Annotated[bool, Query(description="Só em aberto com SLA estourado")] = False,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Usuário comum vê só os próprios chamados; admin e tecnico veem todos."""
    stmt = select(Ticket)
    if not _is_staff(user):
        stmt = stmt.where(Ticket.requester_id == user.id)
    if q:
        stmt = stmt.where(
            or_(
                Ticket.title.icontains(q, autoescape=True),
                Ticket.description.icontains(q, autoescape=True),
            )
        )
    if status_:
        stmt = stmt.where(Ticket.status == status_)
    if priority:
        stmt = stmt.where(Ticket.priority == priority)
    if assignee_id is not None:
        stmt = stmt.where(Ticket.assignee_id == assignee_id)
    if overdue:
        stmt = stmt.where(is_overdue())
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(Ticket.id.desc()).offset(skip).limit(limit)).all()
    return TicketList(total=total, items=items)


def is_overdue():
    """Condição SQL: em aberto e com o prazo de resolução vencido (respeitando pausas)."""
    fim = func.coalesce(Ticket.clock_stopped_at, utcnow())
    return Ticket.status.in_(sla.OPEN) & (fim > Ticket.resolution_due)


@router.get("/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: int, user: CurrentUser, db: DbSession):
    return _get_visible(db, ticket_id, user)


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(ticket_id: int, data: TicketUpdate, user: StaffUser, db: DbSession):
    """Triagem: categoria, prioridade (recalcula o SLA), responsável e ativo."""
    ticket = _get_visible(db, ticket_id, user, lock=True)
    if ticket.status == "fechado":
        raise HTTPException(status.HTTP_409_CONFLICT, "Chamado fechado não pode ser alterado")
    changes = data.model_dump(exclude_unset=True)
    for campo in ("category", "priority"):
        if campo in changes and changes[campo] is None:
            changes.pop(campo)
    if changes.get("assignee_id") is not None:
        tecnico = db.get(User, changes["assignee_id"])
        if not tecnico or not tecnico.is_active or not _is_staff(tecnico):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "O responsável deve ser um admin ou tecnico ativo"
            )
    _check_asset(db, changes.get("asset_id"), user)

    for campo, valor in changes.items():
        antigo = getattr(ticket, campo)
        if antigo != valor:
            setattr(ticket, campo, valor)
            _event(db, ticket, user, campo, antigo, valor)
    if "priority" in changes:
        ticket.recalc_sla()
    db.commit()
    audit("ticket_updated", ticket_id=ticket.id, actor_id=user.id, fields=sorted(changes))
    return ticket


@router.post("/{ticket_id}/status", response_model=TicketOut)
def change_status(ticket_id: int, data: StatusChange, user: CurrentUser, db: DbSession):
    """Move o chamado. O solicitante só pode fechar ou reabrir um chamado já resolvido."""
    ticket = _get_visible(db, ticket_id, user, lock=True)
    if not _is_staff(user) and ticket.status != "resolvido":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta ação")
    old = ticket.status
    _apply_status(db, ticket, data.status, user, utcnow())
    if data.comment:
        db.add(TicketComment(ticket_id=ticket.id, author_id=user.id, body=data.comment))
    db.commit()
    audit("ticket_status", ticket_id=ticket.id, actor_id=user.id, old=old, new=ticket.status)
    return ticket


@router.get("/{ticket_id}/comments", response_model=list[CommentOut])
def list_comments(ticket_id: int, user: CurrentUser, db: DbSession):
    _get_visible(db, ticket_id, user)
    stmt = select(TicketComment).where(TicketComment.ticket_id == ticket_id)
    if not _is_staff(user):
        stmt = stmt.where(TicketComment.internal.is_(False))
    return db.scalars(stmt.order_by(TicketComment.id)).all()


@router.post("/{ticket_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(ticket_id: int, data: CommentCreate, user: CurrentUser, db: DbSession):
    """Comentário público da TI conta como primeira resposta. Se o chamado está
    'aguardando' e o solicitante responde, ele volta para 'em_andamento'."""
    ticket = _get_visible(db, ticket_id, user, lock=True)
    if ticket.status == "fechado":
        raise HTTPException(status.HTTP_409_CONFLICT, "Chamado fechado não aceita comentários")
    if data.internal and not _is_staff(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Comentário interno é só para a equipe")
    now = utcnow()
    comment = TicketComment(ticket_id=ticket.id, author_id=user.id, **data.model_dump())
    db.add(comment)
    if user.id == ticket.requester_id:
        if ticket.status == "aguardando" and not data.internal:
            _apply_status(db, ticket, "em_andamento", user, now)
    elif not data.internal:
        ticket.first_response_at = ticket.first_response_at or now
    db.commit()
    return comment


@router.get("/{ticket_id}/history", response_model=list[EventOut])
def history(ticket_id: int, user: StaffUser, db: DbSession):
    _get_visible(db, ticket_id, user)
    stmt = select(TicketEvent).where(TicketEvent.ticket_id == ticket_id)
    return db.scalars(stmt.order_by(TicketEvent.id)).all()
