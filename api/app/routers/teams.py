"""Équipes autonomes et fiche d'un membre.

- Une équipe a des managers et des membres (comptes ou intervenants sans connexion).
- Elle porte ses propres interventions (équipe propriétaire) et peut être associée à celles
  d'autres équipes ; on peut aussi lui confier des tâches précises, d'une équipe à l'autre.
- La fiche d'un membre montre ses équipes, ses interventions et ses tâches, selon le lien qu'on
  a avec lui (voir app/teams.py).

Tout le monde peut créer une équipe et en devient manager. Seuls ses managers (et les
administrateurs) changent ses membres : ajouter quelqu'un à une équipe lui ouvre les
interventions de l'équipe, c'est donc une décision de manager.
"""

import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from .. import audit, notify, teams
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, require
from ..models import (
    NodeAssignee,
    NodeKind,
    NodeLive,
    NodeStatus,
    NodeTeam,
    PlanNode,
    Project,
    ProjectRole,
    ProjectTeam,
    Team,
    TeamInvitation,
    TeamMember,
    TeamRole,
    User,
)
from ..schemas import DirectoryEntry, NodeOut, PersonIn
from ..security import Action

router = APIRouter(tags=["equipes"])

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


# --- Schémas ---------------------------------------------------------------------------


class TeamIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    color: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        if not COLOR.match(v):
            raise ValueError("couleur attendue au format #rrggbb")
        return v.lower()


class TeamPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    color: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return " ".join(v.split()) if v else v

    @field_validator("color")
    @classmethod
    def _color(cls, v: str | None) -> str | None:
        return TeamIn._color(v)


class TeamSummary(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    color: str | None
    members: int
    managers: list[str]
    projects: int
    # Mon rôle dans l'équipe (manager, membre) ; vide = je n'en fais pas partie.
    my_role: str | None
    can_manage: bool


class TeamMemberIn(BaseModel):
    user_id: uuid.UUID
    role: TeamRole = TeamRole.membre


class TeamMemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str | None
    has_login: bool
    role: str
    overdue: int = 0
    in_progress: int = 0
    upcoming: int = 0
    done: int = 0


class TeamProject(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    kind: str
    status: NodeStatus
    window_start: datetime | None
    window_end: datetime | None
    owner: bool
    role: ProjectRole
    can_open: bool


class TaskRow(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_code: str
    project_title: str
    title: str
    kind: NodeKind
    status: NodeStatus
    due_at: datetime | None
    start_at: datetime | None
    finished_at: datetime | None = None
    is_lead: bool = False
    can_open: bool


class InvitationOut(BaseModel):
    team_id: uuid.UUID
    team_name: str
    user_id: uuid.UUID
    display_name: str
    role: str
    invited_by: str | None
    created_at: datetime


class TeamDetail(TeamSummary):
    member_list: list[TeamMemberOut]
    project_list: list[TeamProject]
    tasks: list[TaskRow]
    # Invitations en attente (visibles des managers de l'équipe)
    invitations: list[InvitationOut] = []


class ProjectTeamIn(BaseModel):
    team_id: uuid.UUID
    owner: bool = False
    role: ProjectRole = ProjectRole.technicien


class ProjectTeamOut(BaseModel):
    team_id: uuid.UUID
    name: str
    color: str | None
    owner: bool
    role: ProjectRole
    members: int


class PersonTeam(BaseModel):
    id: uuid.UUID
    name: str
    color: str | None
    role: str


class PersonProject(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    kind: str
    status: NodeStatus
    window_start: datetime | None
    # Rôle de la personne sur l'intervention ; vide = seulement affectée à des tâches.
    role: ProjectRole | None
    can_open: bool
    tasks: int
    done: int
    overdue: int


class PersonProfile(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str | None
    has_login: bool
    # full : manager, administrateur ou soi-même ; shared : lien d'équipe ou d'intervention.
    access: str
    teams: list[PersonTeam]
    projects: list[PersonProject]
    tasks: list[TaskRow]


# --- Outils ----------------------------------------------------------------------------


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


async def _team(db: AsyncSession, team_id: uuid.UUID) -> Team:
    team = await db.get(Team, team_id)
    if team is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Équipe introuvable")
    return team


async def _can_manage(db: AsyncSession, team: Team, user: User) -> bool:
    return user.is_admin or await teams.is_team_manager(db, team.id, user.id)


async def _manageable(db: AsyncSession, team_id: uuid.UUID, user: User) -> Team:
    team = await _team(db, team_id)
    if not await _can_manage(db, team, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux managers de l'équipe")
    return team


async def _summaries(db: AsyncSession, user: User, only: list[uuid.UUID] | None = None) -> list[TeamSummary]:
    q = select(Team).order_by(func.lower(Team.name))
    if only is not None:
        q = q.where(Team.id.in_(only))
    rows = (await db.execute(q)).scalars().all()
    if not rows:
        return []
    ids = [t.id for t in rows]
    q_members = (
        select(TeamMember.team_id, TeamMember.user_id, TeamMember.role, User.display_name)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id.in_(ids), User.deleted_at.is_(None))
    )
    count: dict = {}
    managers: dict = {}
    mine: dict = {}
    for tid, uid, role, name in (await db.execute(q_members)).all():
        count[tid] = count.get(tid, 0) + 1
        if role == TeamRole.manager:
            managers.setdefault(tid, []).append(name)
        if uid == user.id:
            mine[tid] = role
    q_projects = (
        select(ProjectTeam.team_id, func.count())
        .join(Project, Project.id == ProjectTeam.project_id)
        .where(ProjectTeam.team_id.in_(ids), Project.deleted_at.is_(None))
        .group_by(ProjectTeam.team_id)
    )
    projects = dict((await db.execute(q_projects)).all())
    return [
        TeamSummary(
            id=t.id,
            name=t.name,
            description=t.description,
            color=t.color,
            members=count.get(t.id, 0),
            managers=sorted(managers.get(t.id, []), key=str.lower),
            projects=projects.get(t.id, 0),
            my_role=mine.get(t.id),
            can_manage=user.is_admin or mine.get(t.id) == TeamRole.manager,
        )
        for t in rows
    ]


async def _tasks(
    db: AsyncSession, node_ids: set, viewer_roles: dict, bypass: bool, lead_of: uuid.UUID | None = None
) -> list[TaskRow]:
    if not node_ids:
        return []
    q = (
        select(PlanNode, Project, NodeLive.finished_at)
        .join(Project, Project.id == PlanNode.project_id)
        .outerjoin(NodeLive, NodeLive.node_id == PlanNode.id)
        .where(PlanNode.id.in_(list(node_ids)), Project.deleted_at.is_(None), PlanNode.kind != NodeKind.phase)
    )
    out = []
    for n, p, finished in (await db.execute(q)).all():
        out.append(
            TaskRow(
                id=n.id,
                project_id=p.id,
                project_code=p.code,
                project_title=p.title,
                title=n.title,
                kind=n.kind,
                status=n.status,
                due_at=n.due_at,
                start_at=n.start_at,
                finished_at=finished,
                is_lead=lead_of is not None and any(a.user_id == lead_of and a.is_lead for a in n.assignees),
                can_open=bypass or p.id in viewer_roles,
            )
        )
    out.sort(key=lambda t: (t.due_at is None, _aware(t.due_at) or datetime.min.replace(tzinfo=UTC), t.project_code))
    return out


def _bucket(status_: NodeStatus, due: datetime | None, now: datetime) -> str:
    if status_ == NodeStatus.termine:
        return "done"
    if due is not None and _aware(due) < now:
        return "overdue"
    if status_ == NodeStatus.en_cours:
        return "in_progress"
    return "upcoming"


async def _record(db, request: Request, user: User, action: str, obj, before=None, after=None, kind="team"):
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type=kind,
        object_id=obj,
        before=before,
        after=after,
    )


# --- Équipes -------------------------------------------------------------------------------


@router.get("/teams", response_model=list[TeamSummary])
async def list_teams(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Toutes les équipes de l'installation (nom, managers, effectif) : on en a besoin pour
    associer une équipe à une intervention ou lui confier une tâche. Le détail reste réservé."""
    return await _summaries(db, user)


@router.post("/teams", response_model=TeamSummary, status_code=201)
async def create_team(
    body: TeamIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    if (await db.execute(select(Team.id).where(func.lower(Team.name) == body.name.lower()))).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Une équipe porte déjà ce nom")
    team = Team(name=body.name, description=body.description, color=body.color, created_by=user.id)
    db.add(team)
    await db.flush()
    # Celui qui crée l'équipe en est le premier manager.
    db.add(TeamMember(team_id=team.id, user_id=user.id, role=TeamRole.manager))
    await _record(db, request, user, "team_create", team.id, after=body.model_dump())
    await db.commit()
    return (await _summaries(db, user, [team.id]))[0]


@router.get("/teams/{team_id}", response_model=TeamDetail)
async def team_detail(team_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Tableau de bord de l'équipe : ses membres et leur charge, ses interventions, ses tâches.
    Réservé à ses membres et aux administrateurs."""
    team = await _team(db, team_id)
    member = await db.get(TeamMember, (team.id, user.id))
    if member is None and not user.is_admin:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Équipe introuvable")
    summary = (await _summaries(db, user, [team.id]))[0]
    bypass = admin_bypass(user)
    roles = await teams.project_roles(db, user.id)
    now = datetime.now(UTC)

    q_members = (
        select(TeamMember.role, User)
        .join(User, User.id == TeamMember.user_id)
        .where(TeamMember.team_id == team.id, User.deleted_at.is_(None))
    )
    members = [(role, u) for role, u in (await db.execute(q_members)).all()]
    q_links = (
        select(ProjectTeam, Project)
        .join(Project, Project.id == ProjectTeam.project_id)
        .where(ProjectTeam.team_id == team.id, Project.deleted_at.is_(None))
        .order_by(Project.window_start)
    )
    links = (await db.execute(q_links)).all()
    pids = [p.id for _, p in links]

    # Charge de chaque membre dans les interventions de l'équipe.
    load: dict = {u.id: {"overdue": 0, "in_progress": 0, "upcoming": 0, "done": 0} for _, u in members}
    if pids and load:
        q_work = (
            select(NodeAssignee.user_id, PlanNode.status, PlanNode.due_at)
            .join(PlanNode, PlanNode.id == NodeAssignee.node_id)
            .where(
                PlanNode.project_id.in_(pids),
                PlanNode.kind != NodeKind.phase,
                NodeAssignee.user_id.in_(list(load)),
            )
        )
        for uid, st, due in (await db.execute(q_work)).all():
            load[uid][_bucket(st, due, now)] += 1

    member_list = [
        TeamMemberOut(
            user_id=u.id,
            display_name=u.display_name,
            email=u.email,
            has_login=u.has_login,
            role=role,
            **load[u.id],
        )
        for role, u in members
    ]
    member_list.sort(key=lambda m: (m.role != TeamRole.manager, m.display_name.lower()))
    project_list = [
        TeamProject(
            id=p.id,
            code=p.code,
            title=p.title,
            kind=p.kind,
            status=p.status,
            window_start=p.window_start,
            window_end=p.window_end,
            owner=link.owner,
            role=link.role,
            can_open=bypass or p.id in roles,
        )
        for link, p in links
    ]
    shared = set((await db.execute(select(NodeTeam.node_id).where(NodeTeam.team_id == team.id))).scalars().all())
    tasks = await _tasks(db, shared, roles, bypass)
    invitations = await _invitations(db, team_id=team.id) if await _can_manage(db, team, user) else []
    return TeamDetail(
        **summary.model_dump(),
        member_list=member_list,
        project_list=project_list,
        tasks=tasks,
        invitations=invitations,
    )


async def _invitations(
    db: AsyncSession, *, team_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None
) -> list[InvitationOut]:
    inviter = aliased(User)
    q = (
        select(TeamInvitation, Team.name, User.display_name, inviter.display_name)
        .join(Team, Team.id == TeamInvitation.team_id)
        .join(User, User.id == TeamInvitation.user_id)
        .outerjoin(inviter, inviter.id == TeamInvitation.invited_by)
        .where(User.deleted_at.is_(None))
        .order_by(TeamInvitation.created_at)
    )
    if team_id is not None:
        q = q.where(TeamInvitation.team_id == team_id)
    if user_id is not None:
        q = q.where(TeamInvitation.user_id == user_id)
    return [
        InvitationOut(
            team_id=inv.team_id,
            team_name=name,
            user_id=inv.user_id,
            display_name=who,
            role=inv.role,
            invited_by=by,
            created_at=inv.created_at,
        )
        for inv, name, who, by in (await db.execute(q)).all()
    ]


async def _notify_invitation(db: AsyncSession, outbox: notify.Outbox, team: Team, person: User, by: User) -> None:
    cfg = await outbox.config(db)

    def build(lang: str) -> notify.Message:
        if lang == "en":
            title = f"Invitation to the team {team.name}"
            body = f"{by.display_name} invites you to join the team {team.name}. Accept or decline it in Teams."
        else:
            title = f"Invitation dans l'équipe {team.name}"
            body = f"{by.display_name} vous invite dans l'équipe {team.name}. Acceptez ou refusez dans Équipes."
        return notify.Message(event="security", title=title, body=body, link=notify.link(cfg))

    await notify.emit(db, outbox, recipients={person.id}, actor_id=by.id, build=build)


@router.get("/me/team-invitations", response_model=list[InvitationOut])
async def my_invitations(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await _invitations(db, user_id=user.id)


@router.post("/teams/{team_id}/invitations/accept", response_model=TeamDetail)
async def accept_invitation(
    team_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """La personne invitée accepte : elle devient membre (ou manager) de l'équipe."""
    inv = await db.get(TeamInvitation, (team_id, user.id))
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    if await db.get(TeamMember, (team_id, user.id)) is None:
        db.add(TeamMember(team_id=team_id, user_id=user.id, role=inv.role))
    await db.delete(inv)
    await _record(db, request, user, "team_join", team_id, after={"user_id": str(user.id), "role": inv.role})
    await db.commit()
    return await team_detail(team_id, user, db)


@router.delete("/teams/{team_id}/invitations/{user_id}", status_code=204)
async def drop_invitation(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Refus par la personne invitée, ou retrait par un manager de l'équipe."""
    inv = await db.get(TeamInvitation, (team_id, user_id))
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation introuvable")
    if user_id != user.id and not await _can_manage(db, await _team(db, team_id), user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux managers de l'équipe")
    await db.delete(inv)
    await _record(db, request, user, "team_invitation_drop", team_id, before={"user_id": str(user_id)})
    await db.commit()


@router.patch("/teams/{team_id}", response_model=TeamSummary)
async def update_team(
    team_id: uuid.UUID,
    body: TeamPatch,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    team = await _manageable(db, team_id, user)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name") is None:
        changes.pop("name", None)
    if "name" in changes:
        same = select(Team.id).where(func.lower(Team.name) == changes["name"].lower(), Team.id != team.id)
        if (await db.execute(same)).first():
            raise HTTPException(status.HTTP_409_CONFLICT, "Une équipe porte déjà ce nom")
    before = {k: getattr(team, k) for k in changes}
    for k, v in changes.items():
        setattr(team, k, v)
    await _record(db, request, user, "team_update", team.id, before=before, after=changes)
    await db.commit()
    return (await _summaries(db, user, [team.id]))[0]


@router.delete("/teams/{team_id}", status_code=204)
async def delete_team(
    team_id: uuid.UUID,
    confirm: str,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Supprime l'équipe. Ses interventions et ses tâches restent ; ses membres perdent seulement
    l'accès qu'ils tenaient de l'équipe. Le nom de l'équipe est demandé en confirmation."""
    team = await _manageable(db, team_id, user)
    if confirm.strip().lower() != team.name.lower():
        raise HTTPException(422, {"problems": ["le nom saisi ne correspond pas à celui de l'équipe"]})
    await db.execute(delete(NodeTeam).where(NodeTeam.team_id == team.id))
    await db.execute(delete(ProjectTeam).where(ProjectTeam.team_id == team.id))
    await db.execute(delete(TeamMember).where(TeamMember.team_id == team.id))
    await db.execute(delete(TeamInvitation).where(TeamInvitation.team_id == team.id))
    await _record(db, request, user, "team_delete", team.id, before={"name": team.name})
    await db.delete(team)
    await db.commit()


async def _managers_left(db: AsyncSession, team_id: uuid.UUID, without: uuid.UUID) -> int:
    q = (
        select(func.count())
        .select_from(TeamMember)
        .where(TeamMember.team_id == team_id, TeamMember.role == TeamRole.manager, TeamMember.user_id != without)
    )
    return (await db.execute(q)).scalar_one()


@router.put("/teams/{team_id}/members", response_model=TeamDetail)
async def upsert_team_member(
    team_id: uuid.UUID,
    body: TeamMemberIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Ajoute un membre ou change son rôle. Un intervenant sans connexion peut être membre,
    pas manager : un manager doit pouvoir se connecter pour gérer l'équipe."""
    team = await _manageable(db, team_id, user)
    person = await db.get(User, body.user_id)
    if person is None or person.deleted_at is not None or not person.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    if body.role == TeamRole.manager and not person.has_login:
        raise HTTPException(422, {"problems": ["un intervenant sans connexion ne peut pas être manager"]})
    row = await db.get(TeamMember, (team.id, person.id))
    before = row.role if row else None
    if row is not None and row.role == TeamRole.manager and body.role != TeamRole.manager:
        if await _managers_left(db, team.id, person.id) == 0:
            raise HTTPException(status.HTTP_409_CONFLICT, "Il doit rester au moins un manager dans l'équipe")
    if row is None and person.has_login and person.id != user.id and not user.is_admin:
        # Un compte qui se connecte n'est pas enrôlé d'office : le manager aurait la main sur
        # ses temps, ses absences et sa fiche. La personne accepte l'invitation elle-même.
        inv = await db.get(TeamInvitation, (team.id, person.id))
        if inv is None:
            db.add(TeamInvitation(team_id=team.id, user_id=person.id, role=body.role, invited_by=user.id))
        else:
            inv.role = body.role
        await _record(
            db,
            request,
            user,
            "team_invite",
            team.id,
            after={"user_id": str(person.id), "name": person.display_name, "role": body.role},
        )
        outbox = notify.Outbox()
        await _notify_invitation(db, outbox, team, person, user)
        await db.commit()
        background.add_task(outbox.flush)
        return await team_detail(team.id, user, db)
    if row is None:
        await db.execute(
            delete(TeamInvitation).where(TeamInvitation.team_id == team.id, TeamInvitation.user_id == person.id)
        )
        db.add(TeamMember(team_id=team.id, user_id=person.id, role=body.role))
    else:
        row.role = body.role
    await _record(
        db,
        request,
        user,
        "team_member",
        team.id,
        before={"user_id": str(person.id), "role": before} if before else None,
        after={"user_id": str(person.id), "name": person.display_name, "role": body.role},
    )
    await db.commit()
    return await team_detail(team.id, user, db)


@router.delete("/teams/{team_id}/members/{user_id}", response_model=TeamDetail | None)
async def remove_team_member(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retire un membre (un manager le fait ; chacun peut aussi quitter une équipe)."""
    team = await _team(db, team_id)
    if user_id != user.id and not await _can_manage(db, team, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux managers de l'équipe")
    row = await db.get(TeamMember, (team.id, user_id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette personne n'est pas dans l'équipe")
    if row.role == TeamRole.manager and await _managers_left(db, team.id, user_id) == 0:
        others = await db.execute(select(func.count()).select_from(TeamMember).where(TeamMember.team_id == team.id))
        if others.scalar_one() > 1:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Nommez un autre manager avant de retirer le dernier de l'équipe"
            )
    await db.delete(row)
    await _record(db, request, user, "team_member_remove", team.id, before={"user_id": str(user_id), "role": row.role})
    await db.commit()
    if user_id == user.id and not user.is_admin:
        return None
    return await team_detail(team.id, user, db)


@router.post("/teams/{team_id}/people", response_model=DirectoryEntry, status_code=201)
async def create_team_person(
    team_id: uuid.UUID,
    body: PersonIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Crée un intervenant sans connexion (prestataire, technicien d'un sous-traitant…) et
    l'ajoute à l'équipe. Un administrateur pourra lui ouvrir un accès plus tard."""
    team = await _manageable(db, team_id, user)
    email = body.email.lower() if body.email else None
    if email and (await db.execute(select(User.id).where(User.email == email))).first():
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Une personne existe déjà avec cette adresse : choisissez-la dans la liste"
        )
    person = User(email=email, display_name=body.display_name.strip(), has_login=False, password_hash=None)
    db.add(person)
    await db.flush()
    db.add(TeamMember(team_id=team.id, user_id=person.id, role=TeamRole.membre))
    await _record(
        db,
        request,
        user,
        "person_create",
        person.id,
        after={"display_name": person.display_name, "email": email, "team": str(team.id)},
        kind="user",
    )
    await db.commit()
    return person


# --- Équipes d'une intervention ----------------------------------------------------------


async def _project_teams(db: AsyncSession, project_id: uuid.UUID) -> list[ProjectTeamOut]:
    q = (
        select(ProjectTeam, Team)
        .join(Team, Team.id == ProjectTeam.team_id)
        .where(ProjectTeam.project_id == project_id)
        .order_by(ProjectTeam.owner.desc(), func.lower(Team.name))
    )
    rows = (await db.execute(q)).all()
    ids = [t.id for _, t in rows]
    counts: dict = {}
    if ids:
        q_count = (
            select(TeamMember.team_id, func.count()).where(TeamMember.team_id.in_(ids)).group_by(TeamMember.team_id)
        )
        counts = dict((await db.execute(q_count)).all())
    return [
        ProjectTeamOut(
            team_id=t.id, name=t.name, color=t.color, owner=link.owner, role=link.role, members=counts.get(t.id, 0)
        )
        for link, t in rows
    ]


@router.get("/projects/{project_id}/teams", response_model=list[ProjectTeamOut])
async def list_project_teams(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    return await _project_teams(db, project_id)


@router.put("/projects/{project_id}/teams", response_model=list[ProjectTeamOut])
async def link_team(
    project_id: uuid.UUID,
    body: ProjectTeamIn,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    """Rattache une équipe à l'intervention (ou change son rôle). Ses membres y ont alors accès."""
    team = await _team(db, body.team_id)
    link = await db.get(ProjectTeam, (project_id, team.id))
    before = {"owner": link.owner, "role": link.role} if link else None
    if link is None:
        db.add(ProjectTeam(project_id=project_id, team_id=team.id, owner=body.owner, role=body.role))
    else:
        link.owner = body.owner
        link.role = body.role
    await _record(
        db,
        request,
        user,
        "project_team",
        project_id,
        before=before,
        after={"team_id": str(team.id), "name": team.name, "owner": body.owner, "role": body.role},
        kind="project",
    )
    await db.commit()
    return await _project_teams(db, project_id)


@router.delete("/projects/{project_id}/teams/{team_id}", response_model=list[ProjectTeamOut])
async def unlink_team(
    project_id: uuid.UUID,
    team_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    link = await db.get(ProjectTeam, (project_id, team_id))
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette équipe n'est pas rattachée à l'intervention")
    await db.delete(link)
    await _record(
        db, request, user, "project_team_remove", project_id, before={"team_id": str(team_id)}, kind="project"
    )
    await db.commit()
    # Celui qui retire l'équipe tenait peut-être son accès d'elle : il ne voit plus la liste.
    if await teams.role_on(db, project_id, user.id) is None and not admin_bypass(user):
        return []
    return await _project_teams(db, project_id)


# --- Tâches confiées à une équipe ------------------------------------------------------------


async def _node(db: AsyncSession, project_id: uuid.UUID, node_id: uuid.UUID) -> PlanNode:
    node = await db.get(PlanNode, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nœud introuvable")
    return node


@router.put("/projects/{project_id}/nodes/{node_id}/teams/{team_id}", response_model=NodeOut)
async def add_node_team(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    team_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Confie la tâche à une équipe. Si l'équipe ne travaille pas encore sur l'intervention,
    elle y est associée comme technicienne : sans cela, ses membres ne verraient pas la tâche."""
    node = await _node(db, project_id, node_id)
    team = await _team(db, team_id)
    if any(t.team_id == team.id for t in node.teams):
        return node
    node.teams.append(NodeTeam(team_id=team.id))
    linked = await db.get(ProjectTeam, (project_id, team.id))
    if linked is None:
        db.add(ProjectTeam(project_id=project_id, team_id=team.id, owner=False, role=ProjectRole.technicien))
    node.version += 1
    await _record(
        db,
        request,
        user,
        "assign_team",
        node.id,
        after={"team_id": str(team.id), "name": team.name, "linked": linked is None},
        kind="plan_node",
    )
    await db.commit()
    await db.refresh(node)
    return node


@router.delete("/projects/{project_id}/nodes/{node_id}/teams/{team_id}", response_model=NodeOut)
async def remove_node_team(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    team_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    node = await _node(db, project_id, node_id)
    row = next((t for t in node.teams if t.team_id == team_id), None)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cette équipe n'a pas cette tâche")
    node.teams.remove(row)
    node.version += 1
    await _record(db, request, user, "unassign_team", node.id, before={"team_id": str(team_id)}, kind="plan_node")
    await db.commit()
    await db.refresh(node)
    return node


# --- Fiche d'un membre ----------------------------------------------------------------------


@router.get("/people/{person_id}", response_model=PersonProfile)
async def person_profile(person_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Fiche d'un membre ou d'un intervenant : ses équipes, ses interventions, ses tâches.

    Visible seulement avec un lien (voir app/teams.py). Sans lien, réponse 404 : on ne révèle
    même pas que la personne existe.
    """
    person = await db.get(User, person_id)
    access = None
    if person is not None and person.deleted_at is None:
        access = await teams.person_access(db, user, person.id)
    if access is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fiche introuvable")
    bypass = admin_bypass(user)
    viewer_roles = await teams.project_roles(db, user.id)

    q_teams = (
        select(Team, TeamMember.role)
        .join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == person.id)
        .order_by(func.lower(Team.name))
    )
    rows = (await db.execute(q_teams)).all()
    person_teams = [PersonTeam(id=t.id, name=t.name, color=t.color, role=r) for t, r in rows]

    pids = await teams.person_projects(db, person.id)
    if access == "shared":
        # Lien d'équipe ou d'intervention : seulement ce que je vois déjà moi-même.
        pids = {p for p in pids if bypass or p in viewer_roles}
    their_roles = await teams.project_roles(db, person.id)

    node_ids: set = set()
    if pids:
        q_nodes = (
            select(NodeAssignee.node_id)
            .join(PlanNode, PlanNode.id == NodeAssignee.node_id)
            .where(NodeAssignee.user_id == person.id, PlanNode.project_id.in_(list(pids)))
        )
        node_ids = set((await db.execute(q_nodes)).scalars().all())
    tasks = await _tasks(db, node_ids, viewer_roles, bypass, lead_of=person.id)

    now = datetime.now(UTC)
    per: dict = {}
    for task in tasks:
        c = per.setdefault(task.project_id, {"tasks": 0, "done": 0, "overdue": 0})
        c["tasks"] += 1
        b = _bucket(task.status, task.due_at, now)
        if b == "done":
            c["done"] += 1
        elif b == "overdue":
            c["overdue"] += 1
    projects: list[PersonProject] = []
    if pids:
        q_projects = select(Project).where(Project.id.in_(list(pids))).order_by(Project.window_start)
        for p in (await db.execute(q_projects)).scalars().all():
            projects.append(
                PersonProject(
                    id=p.id,
                    code=p.code,
                    title=p.title,
                    kind=p.kind,
                    status=p.status,
                    window_start=p.window_start,
                    role=their_roles.get(p.id),
                    can_open=bypass or p.id in viewer_roles,
                    **per.get(p.id, {"tasks": 0, "done": 0, "overdue": 0}),
                )
            )
    # L'adresse n'est montrée qu'à qui gère la personne : un collègue n'en a pas besoin ici.
    return PersonProfile(
        id=person.id,
        display_name=person.display_name,
        email=person.email if access == "full" else None,
        has_login=person.has_login,
        access=access,
        teams=person_teams,
        projects=projects,
        tasks=tasks,
    )
