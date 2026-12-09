"""Chronologie (Gantt), chemin critique et plan de retour arrière d'une intervention."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, schedule
from ..db import get_db
from ..deps import client_ip, require
from ..models import NodeDependency, PlanNode, Project, User
from ..security import Action

router = APIRouter(prefix="/projects", tags=["planning"])


async def project_schedule(db: AsyncSession, project_id: uuid.UUID, from_now: bool = False) -> dict:
    """Chronologie calculée d'une intervention (sert aussi aux disponibilités et aux références)."""
    project = await db.get(Project, project_id)
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == project_id))).scalars().all())
    deps = (
        await db.execute(
            select(NodeDependency.node_id, NodeDependency.depends_on_id)
            .join(PlanNode, PlanNode.id == NodeDependency.node_id)
            .where(PlanNode.project_id == project_id)
        )
    ).all()
    return schedule.compute(project, nodes, [tuple(d) for d in deps], from_now=from_now)


class WindowIn(BaseModel):
    window_start: datetime | None = None
    window_end: datetime | None = None
    rollback_deadline: datetime | None = None


class WindowOut(WindowIn):
    pass


@router.get("/{project_id}/schedule")
async def get_schedule(
    project_id: uuid.UUID,
    from_now: bool = False,
    _: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Planning calculé. from_now=true recale ce qui n'est pas fini sur l'heure actuelle."""
    return await project_schedule(db, project_id, from_now=from_now)


@router.put("/{project_id}/window", response_model=WindowOut)
async def set_window(
    project_id: uuid.UUID,
    body: WindowIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Fenêtre d'intervention (début, fin) et heure limite pour décider d'un retour arrière."""
    if body.window_start and body.window_end and body.window_end <= body.window_start:
        raise HTTPException(422, "La fin de la fenêtre doit être après son début")
    project = await db.get(Project, project_id)
    before = {k: schedule.aware(getattr(project, k)) for k in WindowIn.model_fields}
    for k, v in body.model_dump().items():
        setattr(project, k, v)
    project.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update_window",
        object_type="project",
        object_id=project.id,
        before={k: v.isoformat() if v else None for k, v in before.items()},
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return WindowOut(**{k: getattr(project, k) for k in WindowIn.model_fields})
