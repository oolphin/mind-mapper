"""Mode jour J : tableau en direct de la nuit d'intervention.

Le tableau est relu toutes les quelques secondes par l'écran (simple requête GET) : pas de
connexion permanente à faire passer par le proxy, et ça marche avec plusieurs processus d'API.

Les horaires (début, fin de fenêtre, point de non-retour) se règlent par PUT /projects/{id}/window,
la route de la chronologie (schedule.py).

Les boutons du jour J (démarrer, terminer, bloqué, débloquer) passent par une seule route qui
ne demande pas la version du nœud : deux techniciens peuvent agir en même temps sans se gêner.
Un changement d'état fait par la carte (PATCH du nœud) passe par les mêmes règles (on_status).
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, notify
from .. import changes as change_rules
from ..db import get_db
from ..deps import admin_bypass, client_ip, project_role, require
from ..models import (
    NodeDependency,
    NodeKind,
    NodeLive,
    NodeStatus,
    PlanNode,
    Project,
    User,
)
from ..security import Action, is_allowed

router = APIRouter(prefix="/projects", tags=["live"])

TEXT = {
    "fr": {
        "blocked_title": "Tâche bloquée : {task}",
        "blocked_body": "{who} signale un blocage : {reason}",
        "blocked_noreason": "{who} signale un blocage.",
        "dep_title": "« {done} » est terminée",
        "dep_ready": "Vous pouvez démarrer « {task} ».",
        "dep_wait": "« {task} » attend encore {n} tâche(s).",
        "assigned_title": "Nouvelle tâche : {task}",
        "assigned_body": "{who} vous a affecté à « {task} ».",
        "assigned_lead": "{who} vous a nommé responsable de « {task} ».",
    },
    "en": {
        "blocked_title": "Task blocked: {task}",
        "blocked_body": "{who} reports a blocker: {reason}",
        "blocked_noreason": "{who} reports a blocker.",
        "dep_title": "“{done}” is done",
        "dep_ready": "You can start “{task}”.",
        "dep_wait": "“{task}” is still waiting on {n} task(s).",
        "assigned_title": "New task: {task}",
        "assigned_body": "{who} assigned you to “{task}”.",
        "assigned_lead": "{who} made you lead of “{task}”.",
    },
}


def _t(lang: str, key: str, **kw) -> str:
    return TEXT.get(lang, TEXT["fr"])[key].format(**kw)


# --- Règles communes : horodatage et notifications ------------------------------------------


async def _live(db: AsyncSession, node_id: uuid.UUID) -> NodeLive:
    row = await db.get(NodeLive, node_id)
    if row is None:
        row = NodeLive(node_id=node_id)
        db.add(row)
    return row


async def on_status(
    db: AsyncSession,
    outbox: notify.Outbox,
    node: PlanNode,
    old: NodeStatus,
    new: NodeStatus,
    actor: User,
    reason: str | None = None,
) -> None:
    """À appeler quand le statut d'une tâche change, avant le commit."""
    now = datetime.now(UTC)
    if new == NodeStatus.en_cours and old != NodeStatus.en_cours:
        # Demandes de changement : le premier démarrage fait passer les changements approuvés
        # « en cours » ; si la Personnalisation l'exige, rien ne démarre sans changement approuvé.
        if old == NodeStatus.a_faire and (await custom.load(db, "changes")).gate_dayj:
            if not change_rules.ready_for_dayj(await change_rules.project_changes(db, node.project_id)):
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "Aucun changement approuvé pour cette intervention : le démarrage attend l'accord du CAB",
                )
        await change_rules.on_task_started(db, node.project_id, actor)
    live = await _live(db, node.id)
    if new == NodeStatus.en_cours and live.started_at is None:
        live.started_at = now
    if new == NodeStatus.termine:
        live.finished_at = now
        live.started_at = live.started_at or now
    elif old == NodeStatus.termine:
        live.finished_at = None
    if new == NodeStatus.bloque:
        live.blocked_reason, live.blocked_by, live.blocked_at = (reason or None), actor.id, now
    elif old == NodeStatus.bloque:
        live.blocked_reason = live.blocked_by = live.blocked_at = None

    if old == new:
        return
    project = await db.get(Project, node.project_id)
    cfg = await outbox.config(db)
    base = {
        "project_id": str(project.id),
        "project_code": project.code,
        "project_title": project.title,
        "link": notify.link(cfg, project.id),
    }
    if new == NodeStatus.bloque:
        leads = await notify.project_leads(db, project.id)
        lead_of_task = {a.user_id for a in node.assignees if a.is_lead}

        def blocked(lang: str) -> notify.Message:
            body = (
                _t(lang, "blocked_body", who=actor.display_name, reason=reason)
                if reason
                else _t(lang, "blocked_noreason", who=actor.display_name)
            )
            return notify.Message(
                event="blocked",
                title=_t(lang, "blocked_title", task=node.title),
                body=body,
                node_id=str(node.id),
                node_title=node.title,
                **base,
            )

        await notify.emit(db, outbox, recipients=leads | lead_of_task, actor_id=actor.id, build=blocked)

    if new == NodeStatus.termine:
        dependents = (
            (
                await db.execute(
                    select(PlanNode)
                    .join(NodeDependency, NodeDependency.node_id == PlanNode.id)
                    .where(NodeDependency.depends_on_id == node.id)
                )
            )
            .scalars()
            .all()
        )
        for dep in dependents:
            if dep.status == NodeStatus.termine:
                continue
            others = (
                await db.execute(
                    select(PlanNode.status)
                    .join(NodeDependency, NodeDependency.depends_on_id == PlanNode.id)
                    .where(NodeDependency.node_id == dep.id, PlanNode.id != node.id)
                )
            ).scalars()
            waiting = sum(1 for s in others if s != NodeStatus.termine)

            def done(lang: str, dep=dep, waiting=waiting) -> notify.Message:
                body = (
                    _t(lang, "dep_wait", task=dep.title, n=waiting)
                    if waiting
                    else _t(lang, "dep_ready", task=dep.title)
                )
                return notify.Message(
                    event="dependency_done",
                    title=_t(lang, "dep_title", done=node.title),
                    body=body,
                    node_id=str(dep.id),
                    node_title=dep.title,
                    **base,
                )

            await notify.emit(db, outbox, recipients={a.user_id for a in dep.assignees}, actor_id=actor.id, build=done)


async def on_assigned(
    db: AsyncSession, outbox: notify.Outbox, node: PlanNode, person_id: uuid.UUID, actor: User, lead: bool
) -> None:
    project = await db.get(Project, node.project_id)
    cfg = await outbox.config(db)

    def assigned(lang: str) -> notify.Message:
        return notify.Message(
            event="assigned",
            title=_t(lang, "assigned_title", task=node.title),
            body=_t(lang, "assigned_lead" if lead else "assigned_body", who=actor.display_name, task=node.title),
            project_id=str(project.id),
            project_code=project.code,
            project_title=project.title,
            node_id=str(node.id),
            node_title=node.title,
            link=notify.link(cfg, project.id),
        )

    await notify.emit(db, outbox, recipients={person_id}, actor_id=actor.id, build=assigned)


# --- Tableau du jour J -----------------------------------------------------------------------


class LiveTask(BaseModel):
    id: uuid.UUID
    title: str
    kind: NodeKind
    status: NodeStatus
    phase: str | None = None
    due_at: datetime | None = None
    is_key_point: bool = False
    started_at: datetime | None = None
    finished_at: datetime | None = None
    blocked_reason: str | None = None
    blocked_by: str | None = None
    blocked_at: datetime | None = None
    waiting_on: list[str] = []
    people: list[str] = []


class LivePerson(BaseModel):
    user_id: uuid.UUID
    display_name: str
    current: list[LiveTask]
    next: LiveTask | None
    done: int
    total: int


class LiveProject(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    window_start: datetime | None
    window_end: datetime | None
    rollback_deadline: datetime | None


class Totals(BaseModel):
    a_faire: int = 0
    en_cours: int = 0
    termine: int = 0
    bloque: int = 0
    total: int = 0
    percent: int = 0


class LiveChange(BaseModel):
    id: uuid.UUID
    ref: str
    title: str
    state: str
    category: str
    planned_start: datetime | None = None
    planned_end: datetime | None = None


class Board(BaseModel):
    now: datetime
    project: LiveProject
    can_act: bool
    can_edit: bool
    totals: Totals
    people: list[LivePerson]
    blocked: list[LiveTask]
    unassigned: list[LiveTask]
    recent: list[LiveTask]
    # Demandes de changement de l'intervention, et si le démarrage attend leur approbation
    changes: list[LiveChange] = []
    change_gate: bool = False


def _tree_order(nodes: list[PlanNode]) -> dict[uuid.UUID, int]:
    children: dict[uuid.UUID | None, list[PlanNode]] = {}
    for n in nodes:
        children.setdefault(n.parent_id, []).append(n)
    for lst in children.values():
        lst.sort(key=lambda n: n.position)
    order: dict[uuid.UUID, int] = {}
    stack = list(reversed(children.get(None, [])))
    while stack:
        n = stack.pop()
        if n.id in order:
            continue
        order[n.id] = len(order)
        stack.extend(reversed(children.get(n.id, [])))
    for n in nodes:  # nœud orphelin (ne devrait pas arriver) : en fin de liste
        order.setdefault(n.id, len(order))
    return order


class Actual(BaseModel):
    """Début et fin réels d'une tâche, tels que notés à chaque changement de statut."""

    node_id: uuid.UUID
    started_at: datetime | None = None
    finished_at: datetime | None = None


@router.get("/{project_id}/actuals", response_model=list[Actual])
async def actuals(
    project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    """Le réalisé de chaque tâche, pour comparer au prévu (Gantt prévu/réel, burndown, flux cumulés)."""
    ids = select(PlanNode.id).where(PlanNode.project_id == project_id)
    rows = (await db.execute(select(NodeLive).where(NodeLive.node_id.in_(ids)))).scalars().all()
    return [
        Actual(node_id=r.node_id, started_at=r.started_at, finished_at=r.finished_at)
        for r in rows
        if r.started_at or r.finished_at
    ]


@router.get("/{project_id}/live", response_model=Board)
async def board(project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, project_id)
    nodes = (await db.execute(select(PlanNode).where(PlanNode.project_id == project_id))).scalars().all()
    ids = [n.id for n in nodes]
    lives = {r.node_id: r for r in (await db.execute(select(NodeLive).where(NodeLive.node_id.in_(ids)))).scalars()}
    deps = (
        await db.execute(
            select(NodeDependency.node_id, NodeDependency.depends_on_id).where(NodeDependency.node_id.in_(ids))
        )
    ).all()
    people_ids = {a.user_id for n in nodes for a in n.assignees} | {
        r.blocked_by for r in lives.values() if r.blocked_by
    }
    names = {
        u.id: u.display_name
        for u in (await db.execute(select(User).where(User.id.in_(people_ids)))).scalars()
        if u.deleted_at is None
    }
    by_id = {n.id: n for n in nodes}
    order = _tree_order(nodes)

    def phase_of(n: PlanNode) -> str | None:
        p = by_id.get(n.parent_id) if n.parent_id else None
        while p is not None and p.kind != NodeKind.phase and p.parent_id:
            p = by_id.get(p.parent_id)
        return p.title if p is not None else None

    waiting: dict[uuid.UUID, list[str]] = {}
    for nid, on in deps:
        target = by_id.get(on)
        if target is not None and target.status != NodeStatus.termine:
            waiting.setdefault(nid, []).append(target.title)

    def task(n: PlanNode) -> LiveTask:
        live = lives.get(n.id)
        return LiveTask(
            id=n.id,
            title=n.title,
            kind=n.kind,
            status=n.status,
            phase=phase_of(n),
            due_at=n.due_at,
            is_key_point=n.is_key_point,
            started_at=live.started_at if live else None,
            finished_at=live.finished_at if live else None,
            blocked_reason=live.blocked_reason if live else None,
            blocked_by=names.get(live.blocked_by) if live and live.blocked_by else None,
            blocked_at=live.blocked_at if live else None,
            waiting_on=waiting.get(n.id, []),
            people=[names[a.user_id] for a in n.assignees if a.user_id in names],
        )

    work = sorted((n for n in nodes if n.kind != NodeKind.phase), key=lambda n: order[n.id])
    totals = Totals(total=len(work))
    for n in work:
        setattr(totals, n.status.value, getattr(totals, n.status.value) + 1)
    totals.percent = round(100 * totals.termine / totals.total) if totals.total else 0

    def next_key(n: PlanNode):
        far = datetime.max.replace(tzinfo=UTC)
        due = n.due_at if n.due_at is None or n.due_at.tzinfo else n.due_at.replace(tzinfo=UTC)
        return (bool(waiting.get(n.id)), due or far, order[n.id])

    people: list[LivePerson] = []
    for pid, name in sorted(names.items(), key=lambda kv: kv[1].lower()):
        mine = [n for n in work if any(a.user_id == pid for a in n.assignees)]
        if not mine:
            continue
        current = [task(n) for n in mine if n.status in (NodeStatus.en_cours, NodeStatus.bloque)]
        todo = sorted((n for n in mine if n.status == NodeStatus.a_faire), key=next_key)
        people.append(
            LivePerson(
                user_id=pid,
                display_name=name,
                current=current,
                next=task(todo[0]) if todo else None,
                done=sum(1 for n in mine if n.status == NodeStatus.termine),
                total=len(mine),
            )
        )

    finished = [n for n in work if n.status == NodeStatus.termine and lives.get(n.id) and lives[n.id].finished_at]
    finished.sort(key=lambda n: lives[n.id].finished_at, reverse=True)
    role = await project_role(db, project_id, user)
    bypass = admin_bypass(user)
    return Board(
        now=datetime.now(UTC),
        project=LiveProject.model_validate(project, from_attributes=True),
        can_act=is_allowed(role, Action.update_progress, is_admin=bypass),
        can_edit=is_allowed(role, Action.edit_structure, is_admin=bypass),
        totals=totals,
        people=people,
        blocked=[task(n) for n in work if n.status == NodeStatus.bloque],
        unassigned=[task(n) for n in work if not n.assignees and n.status in (NodeStatus.en_cours, NodeStatus.bloque)],
        recent=[task(n) for n in finished[:8]],
        changes=[
            LiveChange(
                id=c.id,
                ref=change_rules.ref(c),
                title=c.title,
                state=c.state,
                category=c.category,
                planned_start=c.planned_start,
                planned_end=c.planned_end,
            )
            for c in await change_rules.project_changes(db, project_id)
            if c.state not in ("annule",)
        ],
        change_gate=(await custom.load(db, "changes")).gate_dayj,
    )


class LiveAction(BaseModel):
    action: Literal["start", "done", "block", "unblock", "reopen"]
    reason: str | None = Field(default=None, max_length=1000)


TARGET = {
    "start": NodeStatus.en_cours,
    "done": NodeStatus.termine,
    "block": NodeStatus.bloque,
    "unblock": NodeStatus.en_cours,
    "reopen": NodeStatus.a_faire,
}


@router.post("/{project_id}/nodes/{node_id}/live", response_model=LiveTask)
async def act(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: LiveAction,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    node = await db.get(PlanNode, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nœud introuvable")
    if body.action == "unblock" and node.status != NodeStatus.bloque:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette tâche n'est pas bloquée")
    old, new = node.status, TARGET[body.action]
    reason = (body.reason or "").strip() or None
    outbox = notify.Outbox()
    node.status = new
    node.version += 1
    await on_status(db, outbox, node, old, new, user, reason)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=f"live_{body.action}",
        object_type="plan_node",
        object_id=node.id,
        before={"status": old.value},
        after={"status": new.value, **({"reason": reason} if reason else {})},
    )
    await db.commit()
    background.add_task(outbox.flush)
    live = await db.get(NodeLive, node.id)
    return LiveTask(
        id=node.id,
        title=node.title,
        kind=node.kind,
        status=node.status,
        started_at=live.started_at if live else None,
        finished_at=live.finished_at if live else None,
        blocked_reason=live.blocked_reason if live else None,
        blocked_at=live.blocked_at if live else None,
    )
