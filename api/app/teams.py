"""Équipes : rôles qu'elles donnent sur les interventions, et qui peut voir la fiche de qui.

Rôle sur une intervention
-------------------------
Un compte a sur une intervention le plus élevé de ces rôles :
- celui donné directement dans l'onglet Membres (table project_member) ;
- celui que donne chacune de ses équipes rattachées à l'intervention (table project_team) :
  le rôle choisi pour l'équipe, ou chef de projet pour le manager d'une équipe propriétaire.

Fiche d'un membre
-----------------
On voit la fiche de quelqu'un quand on a un lien avec lui :
- « full » : c'est soi-même, on est administrateur (avec accès à toutes les interventions),
  ou on est manager d'une de ses équipes. On voit alors toutes ses interventions et tâches ;
  celles où l'on n'a pas accès sont listées sans pouvoir être ouvertes.
- « shared » : on est dans la même équipe, ou on travaille sur une même intervention (membre,
  ou intervenant affecté à une tâche). On ne voit que ce qui se passe dans les interventions
  auxquelles on a soi-même accès : rien n'est révélé au-delà.
- sinon aucune fiche (404, comme pour une intervention inconnue).
"""

import uuid
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .models import (
    NodeAssignee,
    PlanNode,
    Project,
    ProjectMember,
    ProjectRole,
    ProjectTeam,
    TeamInvitation,
    TeamMember,
    TeamRole,
    User,
)


def admin_bypass(user: User) -> bool:
    # Même règle que deps.admin_bypass, recopiée ici pour éviter un import circulaire.
    return user.is_admin and get_settings().admin_sees_all_projects


RANK = {ProjectRole.lecteur: 1, ProjectRole.technicien: 2, ProjectRole.chef_projet: 3}

Access = Literal["full", "shared"]


def best(a: ProjectRole | None, b: ProjectRole | None) -> ProjectRole | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if RANK[a] >= RANK[b] else b


def team_role(link_role: ProjectRole, owner: bool, member_role: str) -> ProjectRole:
    """Rôle qu'un membre d'équipe reçoit sur une intervention rattachée à son équipe."""
    if owner and member_role == TeamRole.manager:
        return ProjectRole.chef_projet
    return link_role


async def project_roles(db: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, ProjectRole]:
    """Rôle effectif de l'utilisateur sur chaque intervention où il en a un (corbeille comprise)."""
    out: dict[uuid.UUID, ProjectRole] = {}
    direct = select(ProjectMember.project_id, ProjectMember.role).where(ProjectMember.user_id == user_id)
    for pid, role in (await db.execute(direct)).all():
        out[pid] = best(out.get(pid), ProjectRole(role))
    via = (
        select(ProjectTeam.project_id, ProjectTeam.role, ProjectTeam.owner, TeamMember.role)
        .join(TeamMember, TeamMember.team_id == ProjectTeam.team_id)
        .where(TeamMember.user_id == user_id)
    )
    for pid, role, owner, member_role in (await db.execute(via)).all():
        out[pid] = best(out.get(pid), team_role(ProjectRole(role), owner, member_role))
    return out


async def role_on(db: AsyncSession, project_id: uuid.UUID, user_id: uuid.UUID) -> ProjectRole | None:
    role = (
        await db.execute(
            select(ProjectMember.role).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        )
    ).scalar_one_or_none()
    out = ProjectRole(role) if role else None
    via = (
        select(ProjectTeam.role, ProjectTeam.owner, TeamMember.role)
        .join(TeamMember, TeamMember.team_id == ProjectTeam.team_id)
        .where(ProjectTeam.project_id == project_id, TeamMember.user_id == user_id)
    )
    for link_role, owner, member_role in (await db.execute(via)).all():
        out = best(out, team_role(ProjectRole(link_role), owner, member_role))
    return out


async def team_ids(db: AsyncSession, user_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """Équipes de l'utilisateur, avec son rôle dans chacune."""
    q = select(TeamMember.team_id, TeamMember.role).where(TeamMember.user_id == user_id)
    return dict((await db.execute(q)).all())


async def is_team_manager(db: AsyncSession, team_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    row = await db.get(TeamMember, (team_id, user_id))
    return row is not None and row.role == TeamRole.manager


async def person_projects(db: AsyncSession, person_id: uuid.UUID) -> set[uuid.UUID]:
    """Interventions actives où la personne travaille : membre (direct ou par équipe) ou affectée
    à une tâche (cas des intervenants sans connexion)."""
    roles = await project_roles(db, person_id)
    q = (
        select(PlanNode.project_id)
        .join(NodeAssignee, NodeAssignee.node_id == PlanNode.id)
        .where(NodeAssignee.user_id == person_id)
        .distinct()
    )
    pids = set(roles) | set((await db.execute(q)).scalars().all())
    if not pids:
        return set()
    alive = select(Project.id).where(Project.id.in_(pids), Project.deleted_at.is_(None))
    return set((await db.execute(alive)).scalars().all())


async def person_access(db: AsyncSession, viewer: User, person_id: uuid.UUID) -> Access | None:
    if viewer.id == person_id or admin_bypass(viewer):
        return "full"
    mine = await team_ids(db, viewer.id)
    theirs = await team_ids(db, person_id)
    if any(mine.get(t) == TeamRole.manager for t in theirs):
        return "full"
    if set(mine) & set(theirs):
        return "shared"
    viewer_projects = set(await project_roles(db, viewer.id))
    if viewer_projects & await person_projects(db, person_id):
        return "shared"
    return None


async def memberships_to_invitations(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Un intervenant sans connexion devient un compte (SSO) : ses équipes, choisies par des
    managers sans son accord, deviennent des invitations qu'il accepte ou non."""
    rows = (await db.execute(select(TeamMember).where(TeamMember.user_id == user_id))).scalars().all()
    for row in rows:
        if await db.get(TeamInvitation, (row.team_id, user_id)) is None:
            db.add(TeamInvitation(team_id=row.team_id, user_id=user_id, role=row.role))
    await db.execute(delete(TeamMember).where(TeamMember.user_id == user_id))
