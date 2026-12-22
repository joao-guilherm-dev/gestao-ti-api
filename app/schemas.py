import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, field_validator

# O banco guarda UTC sem fuso; na saída vai com "Z" para o cliente converter certo.
Utc = Annotated[datetime, PlainSerializer(lambda d: d.isoformat() + "Z", return_type=str)]

Role = Literal["admin", "tecnico", "usuario"]

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,50}$")


def _valida_senha(v: str) -> str:
    if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
        raise ValueError("A senha deve ter pelo menos uma letra e um número")
    return v


class UserBase(BaseModel):
    username: str
    email: EmailStr
    full_name: str = Field(default="", max_length=120)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        if not USERNAME_RE.match(v):
            raise ValueError("Use de 3 a 50 caracteres (letras, números, _ . -)")
        return v.lower()

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.lower()


class UserRegister(UserBase):
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _senha(cls, v: str) -> str:
        return _valida_senha(v)


class UserCreate(UserRegister):
    role: Role = "usuario"


class UserUpdateSelf(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return v.lower() if v else v


class UserUpdateAdmin(UserUpdateSelf):
    role: Role | None = None
    is_active: bool | None = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _senha(cls, v: str) -> str:
        return _valida_senha(v)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: Utc
    last_login: Utc | None
    locked_until: Utc | None


class UserList(BaseModel):
    total: int
    items: list[UserOut]


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class TemporaryPassword(BaseModel):
    temporary_password: str


# ---------------------------------- Ativos ---------------------------------- #
AssetType = Literal[
    "notebook", "desktop", "servidor", "impressora", "rede", "celular", "licenca", "outro"
]
AssetStatus = Literal["em_estoque", "em_uso", "manutencao", "baixado"]


class AssetCreate(BaseModel):
    tag: str = Field(min_length=1, max_length=40, description="Número de patrimônio")
    name: str = Field(min_length=2, max_length=120)
    type: AssetType
    serial: str = Field(default="", max_length=80)
    location: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=2000)

    @field_validator("tag")
    @classmethod
    def _tag(cls, v: str) -> str:
        v = v.strip().upper()
        if not v:
            raise ValueError("Informe o patrimônio")
        return v


class AssetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    type: AssetType | None = None
    serial: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)


class AssetMove(BaseModel):
    """Entrega (`em_uso` + `user_id`), devolução, manutenção ou baixa."""

    status: AssetStatus
    user_id: int | None = None


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tag: str
    name: str
    type: str
    status: str
    serial: str
    location: str
    notes: str
    assigned_to_id: int | None
    created_at: Utc
    updated_at: Utc


class AssetList(BaseModel):
    total: int
    items: list[AssetOut]


# --------------------------------- Chamados --------------------------------- #
Priority = Literal["critica", "alta", "media", "baixa"]
TicketStatus = Literal["aberto", "em_andamento", "aguardando", "resolvido", "fechado"]
Category = Literal["hardware", "software", "rede", "acesso", "email", "impressora", "outro"]


class TicketCreate(BaseModel):
    title: str = Field(min_length=5, max_length=150)
    description: str = Field(min_length=5, max_length=5000)
    category: Category = "outro"
    priority: Priority = "media"
    asset_id: int | None = None
    requester_id: int | None = Field(
        default=None, description="Abrir em nome de outra pessoa (só admin/tecnico)"
    )


class TicketUpdate(BaseModel):
    category: Category | None = None
    priority: Priority | None = None
    assignee_id: int | None = None
    asset_id: int | None = None


class StatusChange(BaseModel):
    status: TicketStatus
    comment: str | None = Field(default=None, min_length=1, max_length=5000)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    internal: bool = Field(default=False, description="Visível só para admin/tecnico")


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author_id: int
    body: str
    internal: bool
    created_at: Utc


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    actor_id: int
    field: str
    old: str | None
    new: str | None
    created_at: Utc


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    category: str
    priority: str
    status: str
    requester_id: int
    assignee_id: int | None
    asset_id: int | None
    created_at: Utc
    first_response_at: Utc | None
    resolved_at: Utc | None
    response_due: Utc
    resolution_due: Utc
    sla_paused: bool
    response_breached: bool
    resolution_breached: bool


class TicketList(BaseModel):
    total: int
    items: list[TicketOut]


class Dashboard(BaseModel):
    tickets_by_status: dict[str, int]
    open_by_priority: dict[str, int]
    open_by_technician: dict[str, int]
    overdue: int
    resolved_30d: int
    sla_compliance_30d: float | None = Field(description="% no prazo; null sem dados")
    avg_resolution_hours_30d: float | None = Field(description="Descontado o tempo pausado")
    assets_by_status: dict[str, int]
