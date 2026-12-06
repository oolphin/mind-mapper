import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, kinds
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..models import Assignment, ChecklistItem, PlanNode, Project, ProjectMember, ProjectRole, User
from ..schemas import (
    ChecklistToggle,
    DirectoryEntry,
    MemberIn,
    MemberOut,
    NodeIn,
    NodeOut,
    NodePatch,
    PersonIn,
    ProjectIn,
    ProjectOut,
)
from ..security import Action

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
async def list_projects(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    q = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.window_start)
    if not admin_bypass(user):
        q = q.join(ProjectMember, ProjectMember.project_id == Project.id).where(ProjectMember.user_id == user.id)
    return (await db.execute(q)).scalars().all()


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(
    body: ProjectIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    project = Project(**body.model_dump(exclude={"with_template"}))
    db.add(project)
    await db.flush()
    # le créateur devient chef de projet
    db.add(ProjectMember(project_id=project.id, user_id=user.id, role=ProjectRole.chef_projet))
    if body.with_template:
        for i, (phase, tasks) in enumerate(kinds.starter_tree(body.kind)):
            parent = PlanNode(project_id=project.id, position=i, kind="phase", title=phase)
            db.add(parent)
            await db.flush()
            for j, (title, key) in enumerate(tasks):
                db.add(
                    PlanNode(
                        project_id=project.id,
                        parent_id=parent.id,
                        position=j,
                        kind="tache",
                        title=title,
                        is_key_point=key,
                    )
                )
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="project",
        object_id=project.id,
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID,
    confirm: str,
    request: Request,
    user: User = Depends(require(Action.delete_project)),
    db: AsyncSession = Depends(get_db),
):
    """Supprime définitivement une intervention et tout son contenu (carte, membres, adressage...).

    Le code de l'intervention doit être renvoyé dans « confirm », comme garde-fou.
    """
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intervention introuvable")
    if confirm.strip() != project.code:
        raise HTTPException(422, {"problems": [f"saisissez le code « {project.code} » pour confirmer"]})
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="project",
        object_id=project.id,
        before={"code": project.code, "title": project.title},
    )
    # Les tables liées sont supprimées en cascade par la base (ON DELETE CASCADE).
    await db.execute(delete(Project).where(Project.id == project_id))
    await db.commit()


@router.get("/{project_id}/nodes", response_model=list[NodeOut])
async def list_nodes(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    q = select(PlanNode).where(PlanNode.project_id == project_id).order_by(PlanNode.parent_id, PlanNode.position)
    return (await db.execute(q)).scalars().all()


async def _node(db: AsyncSession, project_id: uuid.UUID, node_id: uuid.UUID) -> PlanNode:
    node = await db.get(PlanNode, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nœud introuvable")
    return node


@router.post("/{project_id}/nodes", response_model=NodeOut, status_code=201)
async def add_node(
    project_id: uuid.UUID,
    body: NodeIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    if body.parent_id:
        await _node(db, project_id, body.parent_id)
    pos = (
        await db.execute(
            select(func.count())
            .select_from(PlanNode)
            .where(PlanNode.project_id == project_id, PlanNode.parent_id == body.parent_id)
        )
    ).scalar_one()
    node = PlanNode(project_id=project_id, position=pos, **body.model_dump())
    db.add(node)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="plan_node",
        object_id=node.id,
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    await db.refresh(node)
    return node


@router.patch("/{project_id}/nodes/{node_id}", response_model=NodeOut)
async def patch_node(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: NodePatch,
    request: Request,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    if node.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le nœud a été modifié entre-temps, rechargez-le")

    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    structural = set(changes) - {"status"}
    if structural:
        # le technicien ne peut changer que le statut
        await require(Action.edit_structure)(project_id, user, db)

    before = {k: str(getattr(node, k, None)) for k in changes if hasattr(node, k)}
    if "team_id" in changes or "user_id" in changes:
        team_id, user_id = changes.pop("team_id", None), changes.pop("user_id", None)
        if team_id and user_id:
            raise HTTPException(422, "Une équipe ou une personne, pas les deux")
        if user_id:
            person = await db.get(User, user_id)
            if person is None or not person.is_active or person.deleted_at is not None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
        node.assignment = Assignment(team_id=team_id, user_id=user_id) if (team_id or user_id) else None
    for k, v in changes.items():
        setattr(node, k, v)
    node.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="plan_node",
        object_id=node.id,
        before=before,
        after=body.model_dump(mode="json", exclude_unset=True),
    )
    await db.commit()
    await db.refresh(node)
    return node


@router.delete("/{project_id}/nodes/{node_id}")
async def delete_node(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Supprime une tâche, ses sous-tâches, leurs check-lists et leurs affectations."""
    node = await _node(db, project_id, node_id)
    rows = (await db.execute(select(PlanNode.id, PlanNode.parent_id).where(PlanNode.project_id == project_id))).all()
    children: dict = {}
    for nid, parent in rows:
        children.setdefault(parent, []).append(nid)
    doomed, todo = [], [node.id]
    while todo:
        current = todo.pop()
        doomed.append(current)
        todo.extend(children.get(current, []))
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="plan_node",
        object_id=node.id,
        before={"title": node.title, "kind": str(node.kind), "subtasks": len(doomed) - 1},
    )
    # Suppression explicite de tout le sous-arbre (le plus profond d'abord), sans dépendre
    # des cascades de la base pour les sous-tâches.
    for nid in reversed(doomed):
        await db.execute(delete(Assignment).where(Assignment.node_id == nid))
        await db.execute(delete(ChecklistItem).where(ChecklistItem.node_id == nid))
        await db.execute(delete(PlanNode).where(PlanNode.id == nid))
    await db.commit()
    return {"deleted": len(doomed)}


@router.post("/{project_id}/people", response_model=DirectoryEntry, status_code=201)
async def create_person(
    project_id: uuid.UUID,
    body: PersonIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Crée un intervenant à la volée pour l'affecter à une tâche. Il n'a pas d'accès à
    l'application ; un administrateur peut lui en ouvrir un plus tard."""
    email = body.email.lower() if body.email else None
    if email and (await db.execute(select(User.id).where(User.email == email))).first():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Une personne existe déjà avec cette adresse : choisissez-la dans la liste"
        )
    person = User(email=email, display_name=body.display_name.strip(), has_login=False, password_hash=None)
    db.add(person)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="person_create",
        object_type="user",
        object_id=person.id,
        after={"display_name": person.display_name, "email": email, "project": str(project_id)},
    )
    await db.commit()
    return person


@router.put("/{project_id}/checklist/{item_id}", response_model=NodeOut)
async def toggle_item(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    body: ChecklistToggle,
    request: Request,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    item = await db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Élément introuvable")
    node = await _node(db, project_id, item.node_id)
    item.is_done = body.is_done
    item.done_by = user.id if body.is_done else None
    item.done_at = datetime.now(UTC) if body.is_done else None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="check" if body.is_done else "uncheck",
        object_type="checklist_item",
        object_id=item.id,
    )
    await db.commit()
    await db.refresh(node)
    return node


async def _members(db: AsyncSession, project_id: uuid.UUID) -> list[MemberOut]:
    res = await db.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(User.display_name)
    )
    return [MemberOut(user_id=u.id, email=u.email, display_name=u.display_name, role=m.role) for m, u in res.all()]


async def _chefs(db: AsyncSession, project_id: uuid.UUID) -> int:
    q = (
        select(func.count())
        .select_from(ProjectMember)
        .where(ProjectMember.project_id == project_id, ProjectMember.role == ProjectRole.chef_projet)
    )
    return (await db.execute(q)).scalar_one()


@router.get("/{project_id}/members", response_model=list[MemberOut])
async def list_members(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    return await _members(db, project_id)


@router.put("/{project_id}/members", response_model=list[MemberOut])
async def upsert_member(
    project_id: uuid.UUID,
    body: MemberIn,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    target = await db.get(User, body.user_id)
    if target is None or not target.is_active or target.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable ou désactivé")
    if not target.has_login:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Cet intervenant n'a pas d'accès à l'application : un administrateur doit d'abord lui en ouvrir un",
        )
    member = await db.get(ProjectMember, (project_id, body.user_id))
    before = member.role if member else None
    if member and member.role == ProjectRole.chef_projet and body.role != ProjectRole.chef_projet:
        if await _chefs(db, project_id) <= 1:
            raise HTTPException(status.HTTP_409_CONFLICT, "L'intervention doit garder au moins un chef de projet")
    if member:
        member.role = body.role
    else:
        db.add(ProjectMember(project_id=project_id, user_id=body.user_id, role=body.role))
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="member_set",
        object_type="project",
        object_id=project_id,
        before={"user": str(body.user_id), "role": before},
        after={"user": str(body.user_id), "role": body.role},
    )
    await db.commit()
    return await _members(db, project_id)


@router.delete("/{project_id}/members/{user_id}", response_model=list[MemberOut])
async def remove_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    member = await db.get(ProjectMember, (project_id, user_id))
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ce compte n'est pas membre")
    if member.role == ProjectRole.chef_projet and await _chefs(db, project_id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "L'intervention doit garder au moins un chef de projet")
    await db.delete(member)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="member_remove",
        object_type="project",
        object_id=project_id,
        before={"user": str(user_id), "role": member.role},
    )
    await db.commit()
    return await _members(db, project_id)
