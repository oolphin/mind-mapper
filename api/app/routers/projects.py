import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..models import Assignment, ChecklistItem, PlanNode, Project, ProjectMember, ProjectRole, User
from ..schemas import ChecklistToggle, MemberIn, MemberOut, NodeIn, NodeOut, NodePatch, ProjectIn, ProjectOut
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
    project = Project(**body.model_dump())
    db.add(project)
    await db.flush()
    # le créateur devient chef de projet
    db.add(ProjectMember(project_id=project.id, user_id=user.id, role=ProjectRole.chef_projet))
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
    if target is None or not target.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable ou désactivé")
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
