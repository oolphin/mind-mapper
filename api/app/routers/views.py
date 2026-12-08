"""Vues de travail sur les mêmes données que la carte.

- « Mes tâches » : tout ce qui est confié à l'utilisateur connecté, toutes interventions confondues.
- Réglages partagés du tableau (limites de tâches par colonne de statut).

Rien n'est recopié : ces vues lisent les tâches de la carte, et les modifications passent par
les routes habituelles des nœuds (droits, versions et journal compris).
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import acceptance as acceptance_rules
from .. import audit, teams
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..models import (
    Assignment,
    NodeAssignee,
    NodeKind,
    NodeLive,
    NodeStatus,
    PlanNode,
    Project,
    ProjectMember,
    ProjectTeam,
    Team,
    TeamMember,
    TeamRole,
    User,
)
from ..security import Action, is_allowed

router = APIRouter(tags=["vues"])

STATUSES = {s.value for s in NodeStatus}


class MyChecklistItem(BaseModel):
    """Point de check-list tel qu'il s'affiche sous une tâche de « Mes tâches »."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    label: str
    is_done: bool
    is_blocking: bool
    cells: list[str] | None = None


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
    # Fin réelle (passage à « terminé »), pour l'onglet « Terminées » de l'accueil.
    finished_at: datetime | None = None
    # La check-list elle-même, pour la cocher sans ouvrir la carte (mêmes colonnes que la tuile).
    checklist: list[MyChecklistItem] = Field(default_factory=list)
    checklist_columns: list[str] | None = None
    # Où en est la recette de la tâche (pastille), vide s'il n'y en a pas
    acceptance: dict | None = None
    # Couleur de la tâche, ou à défaut celle de son parent le plus proche qui en a une
    color: str | None = None
    project_color: str | None = None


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
    roles = await teams.project_roles(db, user.id)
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
    q_live = select(NodeLive.node_id, NodeLive.finished_at).where(NodeLive.node_id.in_([n.id for n, _ in rows]))
    finished = dict((await db.execute(q_live)).all())
    # Titres des ancêtres, pour situer chaque tâche sans ouvrir la carte.
    pids = {p.id for _, p in rows}
    q_all = select(PlanNode.id, PlanNode.parent_id, PlanNode.title, PlanNode.color).where(PlanNode.project_id.in_(pids))
    every = (await db.execute(q_all)).all()
    up = {i: (parent, title, color) for i, parent, title, color in every}
    out = []
    for n, p in rows:
        path: list[str] = []
        color = n.color
        cur = n.parent_id
        while cur is not None and cur in up and len(path) < 20:
            parent, title, c = up[cur]
            path.insert(0, title)
            color = color or c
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
                finished_at=finished.get(n.id),
                checklist=[MyChecklistItem.model_validate(i) for i in n.checklist],
                checklist_columns=n.checklist_columns or None,
                acceptance=acceptance_rules.brief(n.acceptance),
                color=color,
                project_color=p.color,
            )
        )
    out.sort(key=lambda t: (t.due_at is None, t.due_at or datetime.min, t.project_code, t.title))
    return out


def _aware(dt: datetime | None) -> datetime | None:
    # SQLite rend des dates sans fuseau : elles sont enregistrées en UTC.
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


class PersonStats(BaseModel):
    user_id: uuid.UUID
    display_name: str
    overdue: int
    completed: int
    upcoming: int
    # False : intervenant sans connexion
    has_login: bool = True
    # Je suis manager d'une de ses équipes
    managed: bool = False
    # Équipes que nous avons en commun
    teams: list[str] = []


class HomeStats(BaseModel):
    # Tâches que l'utilisateur a terminées sur la période.
    completed_by_me: int
    people: list[PersonStats]


@router.get("/me/home", response_model=HomeStats)
async def home_stats(
    start: datetime = Query(..., description="Début de la période (semaine ou mois), heure du poste"),
    end: datetime = Query(...),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Chiffres de l'accueil : pour chaque membre de mes équipes et chaque personne qui travaille
    avec moi (membre d'une de mes interventions actives, ou intervenant affecté à leurs tâches),
    ses tâches en retard, terminées sur la période et à venir d'ici sa fin.

    La période vient du navigateur, pour que « cette semaine » suive le fuseau de l'utilisateur.
    Seules les interventions où j'ai un rôle comptent, même pour un administrateur : l'accueil
    parle de mon équipe, pas de toute l'installation.
    """
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, "dates attendues avec leur fuseau")
    if not start < end or end - start > timedelta(days=62):
        raise HTTPException(422, "période de 62 jours au plus")
    now = datetime.now(UTC)
    roles = await teams.project_roles(db, user.id)
    q_alive = select(Project.id).where(Project.id.in_(list(roles)), Project.deleted_at.is_(None))
    pids = list((await db.execute(q_alive)).scalars().all()) if roles else []

    # Mes équipes et leurs membres : ils apparaissent même sans intervention en commun.
    my_teams = await teams.team_ids(db, user.id)
    mates: dict[uuid.UUID, dict] = {}
    if my_teams:
        q_mates = (
            select(TeamMember.user_id, TeamMember.team_id, Team.name)
            .join(Team, Team.id == TeamMember.team_id)
            .where(TeamMember.team_id.in_(list(my_teams)))
        )
        for uid, tid, name in (await db.execute(q_mates)).all():
            m = mates.setdefault(uid, {"teams": [], "managed": False})
            m["teams"].append(name)
            if my_teams.get(tid) == TeamRole.manager:
                m["managed"] = True

    uids: set[uuid.UUID] = set(mates)
    work: list = []
    if pids:
        q_members = select(ProjectMember.user_id).where(ProjectMember.project_id.in_(pids))
        q_team_members = (
            select(TeamMember.user_id)
            .join(ProjectTeam, ProjectTeam.team_id == TeamMember.team_id)
            .where(ProjectTeam.project_id.in_(pids))
        )
        q = (
            select(NodeAssignee.user_id, PlanNode.status, PlanNode.due_at, NodeLive.finished_at)
            .join(PlanNode, PlanNode.id == NodeAssignee.node_id)
            .outerjoin(NodeLive, NodeLive.node_id == PlanNode.id)
            .where(PlanNode.project_id.in_(pids), PlanNode.kind != NodeKind.phase)
        )
        work = list((await db.execute(q)).all())
        uids |= {u for (u,) in (await db.execute(q_members)).all()}
        uids |= {u for (u,) in (await db.execute(q_team_members)).all()}
        uids |= {row[0] for row in work}
    uids.add(user.id)
    q_names = select(User.id, User.display_name, User.has_login).where(User.id.in_(uids), User.deleted_at.is_(None))
    found = {uid: (name, login) for uid, name, login in (await db.execute(q_names)).all()}
    stats = {uid: {"overdue": 0, "completed": 0, "upcoming": 0} for uid in found}
    for uid, status, due, finished in work:
        if uid not in stats:
            continue
        due, finished = _aware(due), _aware(finished)
        if status == NodeStatus.termine:
            if finished is not None and start <= finished < end:
                stats[uid]["completed"] += 1
        elif due is not None and due < now:
            stats[uid]["overdue"] += 1
        elif due is not None and due < end:
            stats[uid]["upcoming"] += 1
    people = [
        PersonStats(
            user_id=uid,
            display_name=found[uid][0],
            has_login=found[uid][1],
            managed=mates.get(uid, {}).get("managed", False),
            teams=sorted(mates.get(uid, {}).get("teams", [])),
            **c,
        )
        for uid, c in stats.items()
        if uid != user.id
    ]
    # Les plus occupés d'abord : ce sont ceux dont on veut des nouvelles.
    people.sort(key=lambda p: (-(p.overdue * 3 + p.upcoming + p.completed), p.display_name.lower()))
    return HomeStats(completed_by_me=stats.get(user.id, {}).get("completed", 0), people=people)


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
