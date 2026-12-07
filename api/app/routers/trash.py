"""Corbeille : restaurer une intervention ou une tâche supprimée, ou l'effacer pour de bon."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, trash
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..models import NodeTrash, Project, ProjectMember, ProjectRole, User
from ..schemas import RestoreResult, TrashedNode, TrashedProject
from ..security import Action

router = APIRouter(prefix="/projects", tags=["corbeille"])


async def _names(db: AsyncSession, ids: set) -> dict:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {i: n for i, n in (await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all()}


async def _can_restore(db: AsyncSession, project_id: uuid.UUID, user: User) -> bool:
    """L'administrateur, ou un chef de projet de l'intervention."""
    if user.is_admin:
        return True
    role = (
        await db.execute(
            select(ProjectMember.role).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id)
        )
    ).scalar_one_or_none()
    return role == ProjectRole.chef_projet


async def _trashed(db: AsyncSession, project_id: uuid.UUID, user: User) -> Project:
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intervention introuvable dans la corbeille")
    if not await _can_restore(db, project_id, user):
        # Même réponse que pour une intervention inconnue : rien n'est révélé aux autres.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intervention introuvable dans la corbeille")
    return project


@router.get("/trash", response_model=list[TrashedProject])
async def list_trashed_projects(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Interventions à la corbeille que l'utilisateur peut restaurer."""
    await trash.purge_expired(db)
    days = await trash.retention_days(db)
    q = select(Project).where(Project.deleted_at.is_not(None)).order_by(Project.deleted_at.desc())
    if not (user.is_admin or admin_bypass(user)):
        q = q.join(ProjectMember, ProjectMember.project_id == Project.id).where(
            ProjectMember.user_id == user.id, ProjectMember.role == ProjectRole.chef_projet
        )
    projects = (await db.execute(q)).scalars().all()
    names = await _names(db, {p.deleted_by for p in projects})
    return [
        TrashedProject(
            id=p.id,
            code=p.code,
            title=p.title,
            kind=p.kind,
            deleted_at=p.deleted_at,
            deleted_by=names.get(p.deleted_by),
            purge_at=trash.purge_date(p.deleted_at, days),
            can_restore=True,
        )
        for p in projects
    ]


@router.post("/{project_id}/restore", status_code=204)
async def restore_project(
    project_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = await _trashed(db, project_id, user)
    project.deleted_at = None
    project.deleted_by = None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="restore",
        object_type="project",
        object_id=project.id,
        after={"code": project.code, "title": project.title},
    )
    await db.commit()


@router.delete("/{project_id}/purge", status_code=204)
async def purge_project(
    project_id: uuid.UUID,
    confirm: str,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Efface tout de suite une intervention de la corbeille. Le code est demandé en garde-fou."""
    project = await _trashed(db, project_id, user)
    if confirm.strip() != project.code:
        raise HTTPException(422, {"problems": [f"saisissez le code « {project.code} » pour confirmer"]})
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="purge",
        object_type="project",
        object_id=project.id,
        before={"code": project.code, "title": project.title},
    )
    await trash.purge_project(db, project_id)
    await db.commit()


# --- Tâches supprimées de la carte ---------------------------------------------------------


@router.get("/{project_id}/trash", response_model=list[TrashedNode])
async def list_trashed_nodes(
    project_id: uuid.UUID, _: User = Depends(require(Action.edit_structure)), db: AsyncSession = Depends(get_db)
):
    await trash.purge_expired(db)
    days = await trash.retention_days(db)
    rows = (
        (
            await db.execute(
                select(NodeTrash).where(NodeTrash.project_id == project_id).order_by(NodeTrash.deleted_at.desc())
            )
        )
        .scalars()
        .all()
    )
    names = await _names(db, {r.deleted_by for r in rows})
    return [
        TrashedNode(
            id=r.id,
            root_id=r.root_id,
            title=r.title,
            count=r.count,
            deleted_at=r.deleted_at,
            deleted_by=names.get(r.deleted_by),
            purge_at=trash.purge_date(r.deleted_at, days),
        )
        for r in rows
    ]


async def _entry(db: AsyncSession, project_id: uuid.UUID, trash_id: uuid.UUID) -> NodeTrash:
    entry = await db.get(NodeTrash, trash_id)
    if entry is None or entry.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Élément introuvable dans la corbeille")
    return entry


@router.post("/{project_id}/trash/{trash_id}/restore", response_model=RestoreResult)
async def restore_node(
    project_id: uuid.UUID,
    trash_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Remet la tâche et son sous-arbre, avec les mêmes identifiants."""
    entry = await _entry(db, project_id, trash_id)
    try:
        count, notes = await trash.restore_nodes(db, project_id, entry.payload)
    except trash.RestoreConflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="restore",
        object_type="plan_node",
        object_id=entry.root_id,
        after={"title": entry.title, "count": count},
    )
    await db.delete(entry)
    await db.commit()
    return RestoreResult(restored=count, notes=notes)


@router.delete("/{project_id}/trash/{trash_id}", status_code=204)
async def purge_node(
    project_id: uuid.UUID,
    trash_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    entry = await _entry(db, project_id, trash_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="purge",
        object_type="plan_node",
        object_id=entry.root_id,
        before={"title": entry.title, "count": entry.count},
    )
    await db.delete(entry)
    await db.commit()
