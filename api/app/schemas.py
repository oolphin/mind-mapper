import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .models import AssetKind, IpStatus, NodeKind, NodeStatus


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    otp: str | None = Field(default=None, pattern=r"^\d{6}$")


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    display_name: str
    is_admin: bool


class LoginOut(BaseModel):
    user: MeOut
    csrf_token: str


class ProjectIn(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=2, max_length=200)
    window_start: datetime | None = None
    window_end: datetime | None = None


class ProjectOut(ProjectIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: NodeStatus


class ChecklistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    label: str
    is_done: bool
    is_blocking: bool


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    team_id: uuid.UUID | None
    user_id: uuid.UUID | None


class NodeIn(BaseModel):
    parent_id: uuid.UUID | None = None
    kind: NodeKind
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime | None = None
    is_key_point: bool = False


class NodePatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: NodeStatus | None = None
    due_at: datetime | None = None
    is_key_point: bool | None = None
    team_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    parent_id: uuid.UUID | None
    position: int
    kind: NodeKind
    title: str
    status: NodeStatus
    due_at: datetime | None
    is_key_point: bool
    version: int
    checklist: list[ChecklistOut]
    assignment: AssignmentOut | None


class ChecklistToggle(BaseModel):
    is_done: bool


class MappingIn(BaseModel):
    hostname: str = Field(min_length=1, max_length=120)
    kind: AssetKind
    subnet_plan_id: uuid.UUID
    old_ip: str = Field(max_length=45)
    new_ip: str = Field(max_length=45)


class MappingOut(BaseModel):
    id: uuid.UUID
    hostname: str
    kind: AssetKind
    subnet: str
    old_ip: str
    new_ip: str
    status: IpStatus
    issues: list[str]


class IpStatusPatch(BaseModel):
    status: IpStatus
