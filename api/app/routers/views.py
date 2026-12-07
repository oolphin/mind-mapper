"""Vues de travail sur les mêmes données que la carte.

- « Mes tâches » : tout ce qui est confié à l'utilisateur connecté, toutes interventions confondues.
- Réglages partagés du tableau (limites de tâches par colonne de statut).

Rien n'est recopié : ces vues lisent les tâches de la carte, et les modifications passent par
les routes habituelles des nœuds (droits, versions et journal compris).
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..models import Assignment, NodeAssignee, NodeKind, NodeStatus, PlanNode, Project, ProjectMember, User
from ..security import Action, is_allowed

router = APIRouter(tags=["vues"])

STATUSES = {s.value for s in NodeStatus}


class MyTask(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_code: str
    project_title: str
    title: str
    kind: NodeKind
    status: NodeStatus
    due_at: datetime | None
    start_at: datetime | None
    is_key_point: bool
    version: int
    # Chemin dans la carte, de la phase jusqu'au parent direct.
    path: list[str]
    items_done: int
    items_total: int
    is_lead: bool
    # Le statut se change avec le droit de suivre l'avancement.
    can_status: bool


class BoardSettings(BaseModel):
    # Limite de tâches par colonne de statut ; absente ou vide = pas de limite.
    wip: dict[str, int | None] = Field(default_factory=dict)

    @field_validator("wip")
    @classmethod
    def _wip(cls, v: dict[str, int | None]) -> dict[str, int | None]:
        out: dict[str, int | None] = {}
        for k, n in v.items():
            if k not in STATUSES:
                raise ValueError(f"statut inconnu : {k}")
            if n is not None and not 1 <= n <= 999:
                raise ValueError("une limite va de 1 à 999")
            out[k] = n
        return out


@router.get("/me/tasks", response_model=list[MyTask])
async def my_tasks(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Tâches où l'utilisateur est affecté (seul ou avec d'autres), interventions actives seulement."""
    bypass = admin_bypass(user)
    q_roles = select(ProjectMember.project_id, ProjectMember.role).where(ProjectMember.user_id == user.id)
    roles = dict((await db.execute(q_roles)).all())
    mine = select(NodeAssignee.node_id).where(NodeAssignee.user_id == user.id)
    team_free = select(Assignment.node_id).where(Assignment.user_id == user.id)
    q = (
        select(PlanNode, Project)
        .join(Project, Project.id == PlanNode.project_id)
        .where(Project.deleted_at.is_(None), or_(PlanNode.id.in_(mine), PlanNode.id.in_(team_free)))
    )
    rows = [(n, p) for n, p in (await db.execute(q)).all() if bypass or p.id in roles]
    if not rows:
        return []
    # Titres des ancêtres, pour situer chaque tâche sans ouvrir la carte.
    pids = {p.id for _, p in rows}
    q_all = select(PlanNode.id, PlanNode.parent_id, PlanNode.title).where(PlanNode.project_id.in_(pids))
    every = (await db.execute(q_all)).all()
    up = {i: (parent, title) for i, parent, title in every}
    out = []
    for n, p in rows:
        path: list[str] = []
        cur = n.parent_id
        while cur is not None and cur in up and len(path) < 20:
            parent, title = up[cur]
            path.insert(0, title)
            cur = parent
        out.append(
            MyTask(
                id=n.id,
                project_id=p.id,
                project_code=p.code,
                project_title=p.title,
                title=n.title,
                kind=n.kind,
                status=n.status,
                due_at=n.due_at,
                start_at=n.start_at,
                is_key_point=n.is_key_point,
                version=n.version,
                path=path,
                items_done=sum(1 for i in n.checklist if i.is_done),
                items_total=len(n.checklist),
                is_lead=any(a.user_id == user.id and a.is_lead for a in n.assignees),
                can_status=is_allowed(roles.get(p.id), Action.update_progress, is_admin=bypass),
            )
        )
    out.sort(key=lambda t: (t.due_at is None, t.due_at or datetime.min, t.project_code, t.title))
    return out


@router.get("/projects/{project_id}/board", response_model=BoardSettings)
async def get_board(project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, project_id)
    return BoardSettings.model_validate(project.board or {})


@router.put("/projects/{project_id}/board", response_model=BoardSettings)
async def save_board(
    project_id: uuid.UUID,
    body: BoardSettings,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Les limites valent pour toute l'équipe : seul qui peut modifier la structure les change."""
    project = await db.get(Project, project_id)
    before = project.board or {}
    clean = {"wip": {k: v for k, v in body.wip.items() if v}}
    project.board = clean
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="board",
        object_id=project.id,
        before=before,
        after=clean,
    )
    await db.commit()
    return BoardSettings.model_validate(clean)
