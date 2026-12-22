from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import exists, func, or_, select

from app.deps import AdminUser, CurrentUser, DbSession, StaffUser
from app.logging_config import audit
from app.models import Asset, Ticket, User
from app.schemas import (
    AssetCreate,
    AssetList,
    AssetMove,
    AssetOut,
    AssetStatus,
    AssetType,
    AssetUpdate,
)

router = APIRouter(prefix="/assets", tags=["ativos"])


def _get_or_404(db, asset_id: int) -> Asset:
    asset = db.get(Asset, asset_id)
    if not asset:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ativo não encontrado")
    return asset


@router.get("", response_model=AssetList)
def list_assets(
    user: CurrentUser,
    db: DbSession,
    q: Annotated[str | None, Query(description="Busca em patrimônio, nome e série")] = None,
    type_: Annotated[AssetType | None, Query(alias="type")] = None,
    status_: Annotated[AssetStatus | None, Query(alias="status")] = None,
    assigned_to_id: int | None = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Usuário comum vê só os ativos que estão com ele."""
    stmt = select(Asset)
    if user.role == "usuario":
        stmt = stmt.where(Asset.assigned_to_id == user.id)
    if q:
        stmt = stmt.where(
            or_(*(c.icontains(q, autoescape=True) for c in (Asset.tag, Asset.name, Asset.serial)))
        )
    if type_:
        stmt = stmt.where(Asset.type == type_)
    if status_:
        stmt = stmt.where(Asset.status == status_)
    if assigned_to_id is not None:
        stmt = stmt.where(Asset.assigned_to_id == assigned_to_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(Asset.tag).offset(skip).limit(limit)).all()
    return AssetList(total=total, items=items)


@router.post("", response_model=AssetOut, status_code=201)
def create_asset(data: AssetCreate, user: StaffUser, db: DbSession):
    if db.scalar(select(exists().where(Asset.tag == data.tag))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um ativo com este patrimônio")
    asset = Asset(**data.model_dump())
    db.add(asset)
    db.commit()
    audit("asset_created", asset_id=asset.id, tag=asset.tag, actor_id=user.id)
    return asset


@router.get("/{asset_id}", response_model=AssetOut)
def get_asset(asset_id: int, _: StaffUser, db: DbSession):
    return _get_or_404(db, asset_id)


@router.patch("/{asset_id}", response_model=AssetOut)
def update_asset(asset_id: int, data: AssetUpdate, user: StaffUser, db: DbSession):
    asset = _get_or_404(db, asset_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    for campo, valor in changes.items():
        setattr(asset, campo, valor)
    db.commit()
    audit("asset_updated", asset_id=asset.id, actor_id=user.id, fields=sorted(changes))
    return asset


@router.post("/{asset_id}/move", response_model=AssetOut)
def move_asset(asset_id: int, data: AssetMove, user: StaffUser, db: DbSession):
    asset = _get_or_404(db, asset_id)
    if asset.status == "baixado":
        raise HTTPException(status.HTTP_409_CONFLICT, "Ativo baixado não pode ser movimentado")
    if data.status == "em_uso":
        destino = db.get(User, data.user_id) if data.user_id is not None else None
        if not destino or not destino.is_active:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Para 'em_uso', informe o user_id de um usuário ativo"
            )
    elif data.user_id is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "user_id só vale para 'em_uso'")
    old, old_user = asset.status, asset.assigned_to_id
    asset.status, asset.assigned_to_id = data.status, data.user_id
    db.commit()
    audit(
        "asset_moved",
        asset_id=asset.id,
        tag=asset.tag,
        actor_id=user.id,
        old=old,
        new=asset.status,
        old_user_id=old_user,
        user_id=asset.assigned_to_id,
    )
    return asset


@router.delete("/{asset_id}", status_code=204)
def delete_asset(asset_id: int, admin: AdminUser, db: DbSession):
    asset = _get_or_404(db, asset_id)
    if db.scalar(select(exists().where(Ticket.asset_id == asset_id))):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Ativo tem chamados vinculados: use a baixa em vez de excluir"
        )
    db.delete(asset)
    db.commit()
    audit("asset_deleted", asset_id=asset_id, actor_id=admin.id)
