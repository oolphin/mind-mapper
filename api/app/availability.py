"""Disponibilités des personnes : congés, absences, formations, astreintes et temps partiel.

Qui voit quoi
-------------
On voit les disponibilités des personnes avec qui l'on travaille : soi-même, les membres de
ses équipes et les personnes des interventions auxquelles on a accès (membres, équipes
rattachées, intervenants affectés aux tâches). L'administrateur qui voit toutes les
interventions voit tout le monde.

Le motif écrit sur une absence (« rendez-vous médical ») n'est montré qu'à ceux qui peuvent la
modifier ; les autres voient seulement le type (congé, absence…) et les dates.

Qui modifie
-----------
- la personne elle-même ;
- un manager d'une de ses équipes, ou un administrateur (accès « full » de la fiche membre) ;
- pour un intervenant sans connexion, qui ne peut rien saisir lui-même : un chef de projet
  d'une intervention où il travaille.

Conflits
--------
Une personne affectée à une tâche qui tombe (même en partie) pendant une absence est signalée :
dans le panneau de la tâche, dans la vue Charge et au moment de l'affectation.
"""

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import teams
from .models import (
    ABSENT_KINDS,
    Availability,
    NodeAssignee,
    PlanNode,
    ProjectMember,
    ProjectRole,
    ProjectTeam,
    TeamMember,
    User,
    WorkPattern,
)
from .schedule import aware

DEFAULT_DAYS = [1, 2, 3, 4, 5]


async def project_people(db: AsyncSession, project_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Personnes qui travaillent sur ces interventions : membres, équipes, intervenants affectés."""
    if not project_ids:
        return set()
    out: set[uuid.UUID] = set()
    out |= set(
        (await db.execute(select(ProjectMember.user_id).where(ProjectMember.project_id.in_(project_ids)))).scalars()
    )
    out |= set(
        (
            await db.execute(
                select(TeamMember.user_id)
                .join(ProjectTeam, ProjectTeam.team_id == TeamMember.team_id)
                .where(ProjectTeam.project_id.in_(project_ids))
            )
        ).scalars()
    )
    out |= set(
        (
            await db.execute(
                select(NodeAssignee.user_id)
                .join(PlanNode, PlanNode.id == NodeAssignee.node_id)
                .where(PlanNode.project_id.in_(project_ids))
            )
        ).scalars()
    )
    return out


async def visible_people(db: AsyncSession, viewer: User) -> set[uuid.UUID]:
    if teams.admin_bypass(viewer):
        return set((await db.execute(select(User.id).where(User.deleted_at.is_(None)))).scalars())
    out = {viewer.id}
    mine = await teams.team_ids(db, viewer.id)
    if mine:
        out |= set((await db.execute(select(TeamMember.user_id).where(TeamMember.team_id.in_(mine)))).scalars())
    out |= await project_people(db, set(await teams.project_roles(db, viewer.id)))
    return out


async def can_edit(db: AsyncSession, viewer: User, person: User) -> bool:
    if await teams.person_access(db, viewer, person.id) == "full":
        return True
    if person.has_login:
        return False
    roles = await teams.project_roles(db, viewer.id)
    lead_on = {pid for pid, role in roles.items() if role == ProjectRole.chef_projet}
    return bool(lead_on & await teams.person_projects(db, person.id))


async def editable_people(db: AsyncSession, viewer: User, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    people = (await db.execute(select(User).where(User.id.in_(ids)))).scalars().all()
    return {p.id for p in people if await can_edit(db, viewer, p)}


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return aware(a_start) < aware(b_end) and aware(b_start) < aware(a_end)


async def periods(
    db: AsyncSession, people: set[uuid.UUID], start: datetime | None = None, end: datetime | None = None
) -> list[Availability]:
    if not people:
        return []
    q = select(Availability).where(Availability.user_id.in_(people))
    if start is not None:
        q = q.where(Availability.end_at > start)
    if end is not None:
        q = q.where(Availability.start_at < end)
    return list((await db.execute(q.order_by(Availability.start_at))).scalars())


async def patterns(db: AsyncSession, people: set[uuid.UUID]) -> dict[uuid.UUID, WorkPattern]:
    if not people:
        return {}
    rows = (await db.execute(select(WorkPattern).where(WorkPattern.user_id.in_(people)))).scalars()
    return {w.user_id: w for w in rows}


def works_on(pattern: WorkPattern | None, day: date) -> bool:
    days = (pattern.work_days if pattern and pattern.work_days else None) or DEFAULT_DAYS
    return day.isoweekday() in days


def conflicts(items: list[dict], assignees: dict, absences: list[Availability]) -> list[dict]:
    """Affectations qui tombent pendant une absence.

    items : lignes de la chronologie (id, start, end, kind) ; assignees : {tâche: [personnes]}.
    Seules les tâches « feuilles » comptent : une phase couvre déjà ses sous-tâches.
    """
    parents = {i["parent_id"] for i in items if i["parent_id"]}
    by_person: dict[uuid.UUID, list[Availability]] = {}
    for a in absences:
        if a.kind in ABSENT_KINDS:
            by_person.setdefault(a.user_id, []).append(a)
    out = []
    for it in items:
        if it["id"] in parents:
            continue
        start, end = it["start"], it["end"]
        if end <= start:
            end = start + timedelta(minutes=1)  # un jalon tombe à un instant précis
        for who in assignees.get(it["id"], ()):
            for a in by_person.get(who, ()):
                if overlaps(start, end, a.start_at, a.end_at):
                    out.append(
                        {
                            "node_id": it["id"],
                            "title": it["title"],
                            "user_id": who,
                            "availability_id": a.id,
                            "kind": a.kind.value,
                            "start_at": aware(a.start_at),
                            "end_at": aware(a.end_at),
                            "task_start": it["start"],
                            "task_end": it["end"],
                        }
                    )
    return out
