import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, notify, teams, trash
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..i18n import request_lang
from ..models import (
    Assignment,
    ChecklistItem,
    NodeAssignee,
    NodeDependency,
    NodeTrash,
    PlanNode,
    Project,
    ProjectMember,
    ProjectRole,
    ProjectTeam,
    Team,
    TeamMember,
    User,
)
from ..schemas import (
    AssigneeIn,
    ChecklistColumns,
    ChecklistFromTemplate,
    ChecklistItemIn,
    ChecklistItemPatch,
    ChecklistOrder,
    ChecklistPaste,
    ChecklistToggle,
    DependencyIn,
    DependencyOut,
    DirectoryEntry,
    LayoutIn,
    MemberIn,
    MemberOut,
    MoveIn,
    NodeIn,
    NodeOut,
    NodePatch,
    PersonIn,
    ProjectColor,
    ProjectIn,
    ProjectOut,
)
from ..security import Action, is_allowed
from . import live

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
async def list_projects(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await trash.purge_expired(db)
    bypass = admin_bypass(user)
    # Rôle donné dans Membres ou par une équipe rattachée à l'intervention.
    roles = await teams.project_roles(db, user.id)
    q = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.window_start)
    if not bypass:
        q = q.where(Project.id.in_(list(roles)))
    projects = (await db.execute(q)).scalars().all()
    for p in projects:
        p.can_edit = is_allowed(roles.get(p.id), Action.edit_structure, is_admin=bypass)
        p.can_check = is_allowed(roles.get(p.id), Action.update_monitoring, is_admin=bypass)
    return projects


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(
    body: ProjectIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    tree = await custom.kind_tree(db, body.kind, request_lang(request))
    if tree is None:
        raise HTTPException(422, f"Type d'intervention inconnu : {body.kind}")
    same = (await db.execute(select(Project.deleted_at).where(Project.code == body.code))).first()
    if same is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ce code est déjà pris par une intervention de la corbeille : restaurez-la ou choisissez un autre code"
            if same[0] is not None
            else "Ce code est déjà pris par une autre intervention",
        )
    team = None
    if body.team_id is not None:
        team = await db.get(Team, body.team_id)
        if team is None or not (admin_bypass(user) or await db.get(TeamMember, (team.id, user.id))):
            raise HTTPException(422, {"problems": ["équipe inconnue, ou dont vous n'êtes pas membre"]})
    project = Project(**body.model_dump(exclude={"with_template", "team_id"}))
    db.add(project)
    await db.flush()
    # le créateur devient chef de projet
    db.add(ProjectMember(project_id=project.id, user_id=user.id, role=ProjectRole.chef_projet))
    if team is not None:
        # Intervention de l'équipe : ses membres y travaillent, ses managers la pilotent.
        db.add(ProjectTeam(project_id=project.id, team_id=team.id, owner=True, role=ProjectRole.technicien))
    if body.with_template:
        for i, (phase, tasks) in enumerate(tree):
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
    project.can_edit = True
    project.can_check = True
    return project


@router.put("/{project_id}/color", response_model=ProjectOut)
async def set_project_color(
    project_id: uuid.UUID,
    body: ProjectColor,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Couleur de repérage de l'intervention (null pour la retirer)."""
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intervention introuvable")
    before = project.color
    project.color = body.color
    project.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update_color",
        object_type="project",
        object_id=project.id,
        before={"color": before},
        after={"color": project.color},
    )
    await db.commit()
    await db.refresh(project)
    project.can_edit = True
    project.can_check = True
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: uuid.UUID,
    confirm: str,
    request: Request,
    user: User = Depends(require(Action.delete_project)),
    db: AsyncSession = Depends(get_db),
):
    """Met l'intervention à la corbeille. Elle disparaît pour tout le monde, mais reste
    restaurable (POST /projects/{id}/restore) jusqu'à la purge.

    Le code de l'intervention doit être renvoyé dans « confirm », comme garde-fou.
    """
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intervention introuvable")
    if confirm.strip() != project.code:
        raise HTTPException(422, {"problems": [f"saisissez le code « {project.code} » pour confirmer"]})
    project.deleted_at = datetime.now(UTC)
    project.deleted_by = user.id
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="trash",
        object_type="project",
        object_id=project.id,
        before={"code": project.code, "title": project.title},
    )
    await db.commit()


@router.get("/{project_id}/nodes", response_model=list[NodeOut])
async def list_nodes(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    q = select(PlanNode).where(PlanNode.project_id == project_id).order_by(PlanNode.parent_id, PlanNode.position)
    return (await db.execute(q)).scalars().all()


async def _person(db: AsyncSession, user_id: uuid.UUID) -> User:
    person = await db.get(User, user_id)
    if person is None or not person.is_active or person.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personne introuvable")
    return person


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
    background: BackgroundTasks,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    outbox = notify.Outbox()
    old_status = node.status
    if node.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le nœud a été modifié entre-temps, rechargez-le")

    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    structural = set(changes) - {"status"}
    if structural:
        # le technicien ne peut changer que le statut
        await require(Action.edit_structure)(project_id, user, db)

    before = {k: str(getattr(node, k, None)) for k in changes if hasattr(node, k)}
    if "team_id" in changes:
        team_id = changes.pop("team_id")
        node.assignment = Assignment(team_id=team_id) if team_id else None
    if "user_id" in changes:
        # Compatibilité : user_id ajoute une personne (responsable si c'est la première), null les retire toutes.
        user_id = changes.pop("user_id")
        if user_id is None:
            node.assignees = []
        else:
            await _person(db, user_id)
            if all(a.user_id != user_id for a in node.assignees):
                lead = not node.assignees
                node.assignees.append(NodeAssignee(user_id=user_id, is_lead=lead))
                await live.on_assigned(db, outbox, node, user_id, user, lead)
    for k, v in changes.items():
        setattr(node, k, v)
    if "status" in changes and changes["status"] is not None:
        await live.on_status(db, outbox, node, old_status, node.status, user)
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
    background.add_task(outbox.flush)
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
    """Supprime une tâche, ses sous-tâches, leurs check-lists et leurs affectations.

    Tout est d'abord photographié dans la corbeille de la carte : trash_id permet de la
    restaurer (annuler), jusqu'à la purge.
    """
    node = await _node(db, project_id, node_id)
    rows = (await db.execute(select(PlanNode.id, PlanNode.parent_id).where(PlanNode.project_id == project_id))).all()
    doomed = trash.subtree(rows, node.id)
    payload = await trash.snapshot(db, project_id, doomed)
    entry = NodeTrash(
        project_id=project_id,
        root_id=node.id,
        title=node.title,
        count=len(doomed),
        payload=payload,
        deleted_by=user.id,
        deleted_at=datetime.now(UTC),
    )
    db.add(entry)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="plan_node",
        object_id=node.id,
        before={"title": node.title, "kind": str(node.kind), "subtasks": len(doomed) - 1},
    )
    await trash.remove_nodes(db, doomed)
    await db.commit()
    return {"deleted": len(doomed), "trash_id": str(entry.id)}


@router.put("/{project_id}/nodes/{node_id}/assignees/{user_id}", response_model=NodeOut)
async def add_assignee(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    body: AssigneeIn | None = None,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Ajoute une personne à la tâche (ou change son rôle de responsable). Un seul responsable."""
    node = await _node(db, project_id, node_id)
    person = await _person(db, user_id)
    lead = bool(body and body.is_lead)
    current = next((a for a in node.assignees if a.user_id == user_id), None)
    was_lead = current is not None and current.is_lead
    added = current is None
    if current is None:
        current = NodeAssignee(user_id=user_id, is_lead=False)
        node.assignees.append(current)
    if lead:
        for a in node.assignees:
            a.is_lead = a is current
    elif body is not None:
        current.is_lead = False
    outbox = notify.Outbox()
    if added or (current.is_lead and not was_lead):
        await live.on_assigned(db, outbox, node, user_id, user, current.is_lead)
    node.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="assign",
        object_type="plan_node",
        object_id=node.id,
        after={"user_id": str(user_id), "name": person.display_name, "is_lead": current.is_lead},
    )
    await db.commit()
    background.add_task(outbox.flush)
    await db.refresh(node)
    return node


@router.delete("/{project_id}/nodes/{node_id}/assignees/{user_id}", response_model=NodeOut)
async def remove_assignee(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    current = next((a for a in node.assignees if a.user_id == user_id), None)
    if current is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette personne n'est pas affectée à la tâche")
    node.assignees.remove(current)
    node.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="unassign",
        object_type="plan_node",
        object_id=node.id,
        before={"user_id": str(user_id), "is_lead": current.is_lead},
    )
    await db.commit()
    await db.refresh(node)
    return node


# --- Carte dynamique : positions, rattachements, dépendances ------------------------------


@router.put("/{project_id}/layout", status_code=204)
async def save_layout(
    project_id: uuid.UUID,
    body: LayoutIn,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Positions des tuiles déplacées à la main. Purement visuel : pas de version ni d'audit."""
    ids = [p.id for p in body.positions]
    nodes = {
        n.id: n
        for n in (await db.execute(select(PlanNode).where(PlanNode.project_id == project_id, PlanNode.id.in_(ids))))
        .scalars()
        .all()
    }
    if len(nodes) != len(set(ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nœud introuvable")
    for pos in body.positions:
        nodes[pos.id].x, nodes[pos.id].y = pos.x, pos.y
    await db.commit()


@router.delete("/{project_id}/layout", status_code=204)
async def reset_layout(
    project_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Revient à la disposition automatique de toute la carte."""
    nodes = (await db.execute(select(PlanNode).where(PlanNode.project_id == project_id))).scalars().all()
    for n in nodes:
        n.x = n.y = None
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="reset_layout", object_type="project", object_id=project_id
    )
    await db.commit()


async def _tree(db: AsyncSession, project_id: uuid.UUID) -> dict:
    rows = (await db.execute(select(PlanNode.id, PlanNode.parent_id).where(PlanNode.project_id == project_id))).all()
    return dict(rows)


def _subtree(parents: dict, root: uuid.UUID) -> set:
    children: dict = {}
    for nid, parent in parents.items():
        children.setdefault(parent, []).append(nid)
    out, todo = set(), [root]
    while todo:
        cur = todo.pop()
        out.add(cur)
        todo.extend(children.get(cur, []))
    return out


@router.post("/{project_id}/nodes/{node_id}/move", response_model=NodeOut)
async def move_node(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: MoveIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Rattache une tâche (et ses sous-tâches) à un autre parent, ou la remet à la racine."""
    node = await _node(db, project_id, node_id)
    if node.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le nœud a été modifié entre-temps, rechargez-le")
    parents = await _tree(db, project_id)
    moved = _subtree(parents, node.id)
    if body.parent_id is not None:
        await _node(db, project_id, body.parent_id)
        if body.parent_id in moved:
            raise HTTPException(422, "Impossible de rattacher une tâche à elle-même ou à l'une de ses sous-tâches")
    old_parent, old_position = node.parent_id, node.position
    reparent = old_parent != body.parent_id
    if reparent:
        node.parent_id = body.parent_id
        node.position = sum(1 for p in parents.values() if p == body.parent_id)
    if body.index is not None:
        # Reclassement : on renumérote les sœurs dans l'ordre affiché, la tâche à son rang.
        q = select(PlanNode).where(PlanNode.project_id == project_id, PlanNode.id != node.id)
        q = q.where(PlanNode.parent_id.is_(None) if body.parent_id is None else PlanNode.parent_id == body.parent_id)
        sisters = sorted((await db.execute(q)).scalars().all(), key=lambda n: (n.position, n.title))
        sisters.insert(min(body.index, len(sisters)), node)
        for i, n in enumerate(sisters):
            n.position = i
    if reparent or body.index is None:
        # Le sous-arbre déplacé suit son nouveau parent sur la carte.
        for n in (await db.execute(select(PlanNode).where(PlanNode.id.in_(moved)))).scalars().all():
            n.x = n.y = None
    node.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="move",
        object_type="plan_node",
        object_id=node.id,
        before={"parent_id": str(old_parent) if old_parent else None, "position": old_position},
        after={"parent_id": str(body.parent_id) if body.parent_id else None, "position": node.position},
    )
    await db.commit()
    await db.refresh(node)
    return node


@router.get("/{project_id}/dependencies", response_model=list[DependencyOut])
async def list_dependencies(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    q = (
        select(NodeDependency)
        .join(PlanNode, PlanNode.id == NodeDependency.node_id)
        .where(PlanNode.project_id == project_id)
    )
    return (await db.execute(q)).scalars().all()


async def _deps(db: AsyncSession, project_id: uuid.UUID) -> list[tuple]:
    q = (
        select(NodeDependency.node_id, NodeDependency.depends_on_id)
        .join(PlanNode, PlanNode.id == NodeDependency.node_id)
        .where(PlanNode.project_id == project_id)
    )
    return [tuple(r) for r in (await db.execute(q)).all()]


@router.post("/{project_id}/dependencies", response_model=DependencyOut, status_code=201)
async def add_dependency(
    project_id: uuid.UUID,
    body: DependencyIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """« depends_on doit être finie avant node » : affichée en pointillés sur la carte."""
    if body.node_id == body.depends_on_id:
        raise HTTPException(422, "Une tâche ne peut pas dépendre d'elle-même")
    waiting = await _node(db, project_id, body.node_id)
    before = await _node(db, project_id, body.depends_on_id)
    existing = await _deps(db, project_id)
    if (body.node_id, body.depends_on_id) in existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce lien existe déjà")
    # Refus des boucles : depends_on ne doit pas déjà attendre node, même indirectement.
    waits_for: dict = {}
    for n, d in existing:
        waits_for.setdefault(n, []).append(d)
    seen, todo = set(), [body.depends_on_id]
    while todo:
        cur = todo.pop()
        if cur == body.node_id:
            raise HTTPException(422, "Ce lien créerait une boucle de dépendances")
        if cur not in seen:
            seen.add(cur)
            todo.extend(waits_for.get(cur, []))
    dep = NodeDependency(node_id=body.node_id, depends_on_id=body.depends_on_id)
    db.add(dep)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="add_dependency",
        object_type="plan_node",
        object_id=waiting.id,
        after={"depends_on": str(before.id), "title": before.title},
    )
    await db.commit()
    return dep


@router.delete("/{project_id}/dependencies/{node_id}/{depends_on_id}", status_code=204)
async def remove_dependency(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    depends_on_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    await _node(db, project_id, node_id)
    res = await db.execute(
        delete(NodeDependency).where(NodeDependency.node_id == node_id, NodeDependency.depends_on_id == depends_on_id)
    )
    if not res.rowcount:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lien introuvable")
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="remove_dependency",
        object_type="plan_node",
        object_id=node_id,
        before={"depends_on": str(depends_on_id)},
    )
    await db.commit()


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


# --- Check-lists : ajout, modification, ordre, suppression, modèles ------------------------


async def _item(db: AsyncSession, project_id: uuid.UUID, item_id: uuid.UUID) -> tuple[ChecklistItem, PlanNode]:
    item = await db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Élément introuvable")
    return item, await _node(db, project_id, item.node_id)


async def _done(db: AsyncSession, node: PlanNode) -> PlanNode:
    node.version += 1
    await db.commit()
    await db.refresh(node, ["checklist", "assignees", "assignment", "version"])
    return node


@router.post("/{project_id}/nodes/{node_id}/checklist", response_model=NodeOut, status_code=201)
async def add_item(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: ChecklistItemIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    end = max((c.position for c in node.checklist), default=-1) + 1
    item = ChecklistItem(label=body.label.strip(), is_blocking=body.is_blocking, position=end, cells=body.cells)
    if body.id is not None:
        if await db.get(ChecklistItem, body.id) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Cet élément existe déjà")
        item.id = body.id
    if body.position is not None and body.position < end:
        # Remis à sa place : les suivants descendent d'un cran.
        for c in node.checklist:
            if c.position >= body.position:
                c.position += 1
        item.position = body.position
    if body.is_done:
        item.is_done, item.done_by, item.done_at = True, user.id, datetime.now(UTC)
    node.checklist.append(item)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="checklist_item",
        object_id=node.id,
        after=body.model_dump(mode="json", exclude_none=True),
    )
    return await _done(db, node)


@router.post("/{project_id}/nodes/{node_id}/checklist/template", response_model=NodeOut, status_code=201)
async def apply_template(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: ChecklistFromTemplate,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Ajoute les éléments d'un modèle à la fin de la check-list, sans doublon de libellé."""
    template = next((t for t in (await custom.load(db, "checklists")).items if t.key == body.template), None)
    if template is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle de check-list introuvable")
    node = await _node(db, project_id, node_id)
    present = {c.label.strip().lower() for c in node.checklist}
    pos = max((c.position for c in node.checklist), default=-1) + 1
    added = 0
    for it in template.items_for(request_lang(request)):
        if it.label.strip().lower() in present:
            continue
        node.checklist.append(ChecklistItem(label=it.label, is_blocking=it.is_blocking, position=pos + added))
        added += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="apply_template",
        object_type="plan_node",
        object_id=node.id,
        after={"template": template.key, "added": added},
    )
    return await _done(db, node)


@router.post("/{project_id}/nodes/{node_id}/checklist/paste", response_model=NodeOut, status_code=201)
async def paste_items(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: ChecklistPaste,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Ajoute d'un coup une liste collée (tableau ou texte), à la fin, sans doublon de libellé."""
    node = await _node(db, project_id, node_id)
    present = {c.label.strip().lower() for c in node.checklist}
    if len(present) + len(body.items) > 1000:
        raise HTTPException(422, "Une check-list ne peut pas dépasser 1000 éléments")
    pos = max((c.position for c in node.checklist), default=-1) + 1
    now = datetime.now(UTC)
    added = 0
    width = 0
    if body.columns:
        # Tableau gardé tel quel : ses en-têtes deviennent ceux de la check-list.
        node.checklist_columns = [" ".join(c.split()) for c in body.columns]
        width = len(body.columns)
    for it in body.items:
        label = " ".join(it.label.split())
        if not label or label.lower() in present:
            continue
        present.add(label.lower())
        item = ChecklistItem(label=label, is_blocking=it.is_blocking, position=pos + added)
        if width and it.cells is not None:
            item.cells = ([" ".join(c.split()) for c in it.cells] + [""] * width)[:width]
        if it.is_done:
            item.is_done, item.done_by, item.done_at = True, user.id, now
        node.checklist.append(item)
        added += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="paste_checklist",
        object_type="plan_node",
        object_id=node.id,
        after={"received": len(body.items), "added": added, "columns": body.columns},
    )
    return await _done(db, node)


@router.put("/{project_id}/nodes/{node_id}/checklist/columns", response_model=NodeOut)
async def set_columns(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: ChecklistColumns,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Renomme les colonnes du tableau, ou revient à une simple liste (columns vide).

    Les cellules des points sont gardées : remettre les colonnes réaffiche le tableau.
    """
    node = await _node(db, project_id, node_id)
    before = node.checklist_columns
    node.checklist_columns = [" ".join(c.split()) for c in body.columns] if body.columns else None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="checklist_columns",
        object_type="plan_node",
        object_id=node.id,
        before={"columns": before},
        after={"columns": node.checklist_columns},
    )
    return await _done(db, node)


@router.put("/{project_id}/nodes/{node_id}/checklist/order", response_model=NodeOut)
async def reorder_items(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: ChecklistOrder,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    items = {c.id: c for c in node.checklist}
    if set(body.ids) != set(items) or len(body.ids) != len(items):
        raise HTTPException(422, "La liste doit contenir chaque élément de la check-list une fois")
    for i, item_id in enumerate(body.ids):
        items[item_id].position = i
    return await _done(db, node)


@router.patch("/{project_id}/checklist/{item_id}", response_model=NodeOut)
async def edit_item(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    body: ChecklistItemPatch,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    item, node = await _item(db, project_id, item_id)
    before = {"label": item.label, "is_blocking": item.is_blocking}
    if body.label is not None:
        item.label = body.label.strip()
    if body.is_blocking is not None:
        item.is_blocking = body.is_blocking
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="checklist_item",
        object_id=item.id,
        before=before,
        after=body.model_dump(exclude_unset=True),
    )
    return await _done(db, node)


@router.delete("/{project_id}/checklist/{item_id}", response_model=NodeOut)
async def delete_item(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    item, node = await _item(db, project_id, item_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="checklist_item",
        object_id=item.id,
        before={"label": item.label},
    )
    node.checklist.remove(item)
    return await _done(db, node)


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
