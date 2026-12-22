import secrets
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import exists, func, or_, select

from app.deps import AdminUser, CurrentUser, DbSession, SettingsDep, StaffUser
from app.logging_config import audit
from app.models import Asset, Ticket, TicketComment, TicketEvent, User
from app.schemas import (
    Role,
    TemporaryPassword,
    UserCreate,
    UserList,
    UserOut,
    UserUpdateAdmin,
)
from app.security import hash_password
from app.services import ensure_unique

router = APIRouter(prefix="/users", tags=["usuários"])

NOT_FOUND = "Usuário não encontrado"


def _get_or_404(db, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return user


@router.get("", response_model=UserList)
def list_users(
    _: StaffUser,
    db: DbSession,
    q: Annotated[str | None, Query(description="Busca em username, e-mail e nome")] = None,
    role: Role | None = None,
    is_active: bool | None = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    stmt = select(User)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.username).like(like),
                func.lower(User.email).like(like),
                func.lower(User.full_name).like(like),
            )
        )
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(User.id).offset(skip).limit(limit)).all()
    return UserList(total=total, items=items)


@router.post("", response_model=UserOut, status_code=201)
def create_user(data: UserCreate, admin: AdminUser, db: DbSession, settings: SettingsDep):
    ensure_unique(db, data.username, data.email)
    user = User(
        username=data.username,
        email=data.email,
        full_name=data.full_name,
        password_hash=hash_password(data.password, settings.pbkdf2_iterations),
        role=data.role,
    )
    db.add(user)
    db.commit()
    audit("user_created", actor_id=admin.id, actor=admin.username, user_id=user.id, role=user.role)
    return user


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, current: CurrentUser, db: DbSession):
    if current.role == "usuario" and current.id != user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta ação")
    return _get_or_404(db, user_id)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, data: UserUpdateAdmin, current: AdminUser, db: DbSession):
    user = _get_or_404(db, user_id)
    if user.id == current.id and (data.role not in (None, "admin") or data.is_active is False):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Você não pode rebaixar ou desativar a própria conta"
        )
    ensure_unique(db, None, data.email, ignore_id=user.id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    for campo, valor in changes.items():
        setattr(user, campo, valor)
    db.add(user)
    db.commit()
    audit(
        "user_updated",
        actor_id=current.id,
        actor=current.username,
        user_id=user.id,
        fields=sorted(changes),
    )
    return user


@router.post("/{user_id}/reset-password", response_model=TemporaryPassword)
def reset_password(user_id: int, admin: AdminUser, db: DbSession, settings: SettingsDep):
    user = _get_or_404(db, user_id)
    temp = secrets.token_urlsafe(10)
    user.password_hash = hash_password(temp, settings.pbkdf2_iterations)
    user.token_version += 1
    db.add(user)
    db.commit()
    audit("password_reset", actor_id=admin.id, actor=admin.username, user_id=user.id)
    return TemporaryPassword(temporary_password=temp)


@router.post("/{user_id}/unlock", response_model=UserOut)
def unlock_user(user_id: int, admin: AdminUser, db: DbSession):
    user = _get_or_404(db, user_id)
    user.failed_attempts = 0
    user.locked_until = None
    db.add(user)
    db.commit()
    audit("user_unlocked", actor_id=admin.id, actor=admin.username, user_id=user.id)
    return user


@router.delete("/{user_id}", status_code=204)
def delete_user(user_id: int, admin: AdminUser, db: DbSession):
    if user_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Você não pode excluir a própria conta")
    user = _get_or_404(db, user_id)
    em_uso = or_(
        exists().where(or_(Ticket.requester_id == user_id, Ticket.assignee_id == user_id)),
        exists().where(TicketComment.author_id == user_id),
        exists().where(TicketEvent.actor_id == user_id),
        exists().where(Asset.assigned_to_id == user_id),
    )
    if db.scalar(select(em_uso)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Usuário tem chamados ou ativos vinculados: desative a conta em vez de excluir",
        )
    db.delete(user)
    db.commit()
    audit("user_deleted", actor_id=admin.id, actor=admin.username, user_id=user_id)
