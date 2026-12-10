"""Validation de recette : qui peut valider, ce que la recette devient, ce qu'on en garde.

Cycle
-----
1. Quelqu'un qui suit l'avancement (technicien, chef de projet) demande la recette d'une tâche
   terminée, d'une phase ou de toute l'intervention. Il peut désigner les valideurs.
2. Un valideur tranche : « validé », « validé avec réserves » (au moins une réserve à lever)
   ou « refusé » (avec un commentaire qui dit pourquoi).
3. Les réserves se lèvent une à une. Quand la dernière l'est, la recette passe à « validé ».
4. Après un refus, une nouvelle demande ouvre un nouveau passage. Un valideur peut aussi
   rouvrir une recette déjà validée.

Qui valide
----------
- les valideurs désignés, s'il y en a ;
- sinon les chefs de projet de l'intervention (rôle direct ou donné par une équipe) ;
- l'administrateur qui voit toutes les interventions, dans tous les cas.

Celui qui a demandé la recette ne peut pas la valider lui-même, sauf s'il a été désigné
nommément : une recette, c'est un deuxième regard.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    Acceptance,
    AcceptanceReserve,
    AcceptanceState,
    ProjectMember,
    ProjectRole,
    ProjectTeam,
    TeamMember,
    User,
)
from .teams import admin_bypass, best, team_role

SEVERITIES = ("mineure", "majeure")


def now() -> datetime:
    return datetime.now(UTC)


async def project_people(db: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, ProjectRole]:
    """Rôle effectif de chaque compte sur l'intervention (Membres et équipes rattachées)."""
    out: dict[uuid.UUID, ProjectRole] = {}
    q = select(ProjectMember.user_id, ProjectMember.role).where(ProjectMember.project_id == project_id)
    for uid, role in (await db.execute(q)).all():
        out[uid] = best(out.get(uid), ProjectRole(role))
    via = (
        select(TeamMember.user_id, ProjectTeam.role, ProjectTeam.owner, TeamMember.role)
        .join(TeamMember, TeamMember.team_id == ProjectTeam.team_id)
        .where(ProjectTeam.project_id == project_id)
    )
    for uid, link_role, owner, member_role in (await db.execute(via)).all():
        out[uid] = best(out.get(uid), team_role(ProjectRole(link_role), owner, member_role))
    return out


async def leads(db: AsyncSession, project_id: uuid.UUID) -> set[uuid.UUID]:
    people = await project_people(db, project_id)
    return {uid for uid, role in people.items() if role == ProjectRole.chef_projet}


def designated(acc: Acceptance) -> set[uuid.UUID]:
    out = set()
    for v in acc.validators or []:
        try:
            out.add(uuid.UUID(str(v)))
        except ValueError:
            continue
    return out


async def deciders(db: AsyncSession, acc: Acceptance) -> set[uuid.UUID]:
    """Comptes qui peuvent trancher cette recette (hors administrateur)."""
    # Celui qui demande la recette ne la valide jamais lui-même, même désigné.
    mine = {acc.requested_by} if acc.requested_by else set()
    chosen = designated(acc) - mine
    if chosen:
        return chosen
    return await leads(db, acc.project_id) - mine


async def can_decide(db: AsyncSession, acc: Acceptance, user: User) -> bool:
    if admin_bypass(user):
        return True
    return user.id in await deciders(db, acc)


def log(acc: Acceptance, user: User | None, action: str, comment: str | None = None, **extra: Any) -> None:
    """Ajoute une étape à l'historique de la recette (nouvelle liste : JSON modifié en place
    ne serait pas vu par SQLAlchemy)."""
    entry = {
        "at": now().isoformat(),
        "by": str(user.id) if user else None,
        "action": action,
        "state": acc.state.value if acc.state else None,
        "round": acc.round,
    }
    if comment:
        entry["comment"] = comment
    entry |= extra
    acc.history = [*(acc.history or []), entry]


def brief(acc: Acceptance | None) -> dict[str, Any] | None:
    if acc is None:
        return None
    return {
        "state": acc.state.value,
        "round": acc.round,
        "reserves_open": acc.reserves_open,
        "reserves_total": acc.reserves_total,
    }


# --- Corbeille : la recette part et revient avec sa tâche ---------------------------------------

RESERVE_COLUMNS = (
    "id",
    "position",
    "label",
    "severity",
    "due_at",
    "created_by",
    "created_at",
    "lifted_by",
    "lifted_at",
    "lift_comment",
)


def _out(v):
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat()
    if hasattr(v, "value"):
        return v.value
    return v


def _uuid(v) -> uuid.UUID | None:
    return uuid.UUID(v) if v else None


def _date(v) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


async def snapshot(db: AsyncSession, node_ids: list[uuid.UUID]) -> list[dict]:
    rows = (await db.execute(select(Acceptance).where(Acceptance.node_id.in_(node_ids)))).scalars().all()
    return [
        {
            "id": str(a.id),
            "node_id": str(a.node_id),
            "state": a.state.value,
            "round": a.round,
            "requested_by": _out(a.requested_by),
            "requested_at": _out(a.requested_at),
            "request_note": a.request_note,
            "validators": list(a.validators or []),
            "decided_by": _out(a.decided_by),
            "decided_at": _out(a.decided_at),
            "decision_comment": a.decision_comment,
            "history": list(a.history or []),
            "created_at": _out(a.created_at),
            "reserves": [{c: _out(getattr(r, c)) for c in RESERVE_COLUMNS} for r in a.reserves],
        }
        for a in rows
    ]


async def remove(db: AsyncSession, node_ids: list[uuid.UUID]) -> None:
    ids = select(Acceptance.id).where(Acceptance.node_id.in_(node_ids))
    await db.execute(delete(AcceptanceReserve).where(AcceptanceReserve.acceptance_id.in_(ids)))
    await db.execute(delete(Acceptance).where(Acceptance.node_id.in_(node_ids)))


async def remove_project(db: AsyncSession, project_id: uuid.UUID) -> None:
    """Recettes restantes d'une intervention effacée pour de bon (celle de l'intervention entière)."""
    ids = select(Acceptance.id).where(Acceptance.project_id == project_id)
    await db.execute(delete(AcceptanceReserve).where(AcceptanceReserve.acceptance_id.in_(ids)))
    await db.execute(delete(Acceptance).where(Acceptance.project_id == project_id))


async def restore(db: AsyncSession, project_id: uuid.UUID, rows: list[dict], people: set[uuid.UUID]) -> None:
    """Remet les recettes photographiées. Une personne supprimée entre-temps n'est plus citée."""

    def keep(v) -> uuid.UUID | None:
        u = _uuid(v)
        return u if u in people else None

    for a in rows:
        acc = Acceptance(
            id=uuid.UUID(a["id"]),
            project_id=project_id,
            node_id=uuid.UUID(a["node_id"]),
            state=AcceptanceState(a["state"]),
            round=a["round"],
            requested_by=keep(a["requested_by"]),
            requested_at=_date(a["requested_at"]),
            request_note=a["request_note"],
            validators=[v for v in a["validators"] if _uuid(v) in people],
            decided_by=keep(a["decided_by"]),
            decided_at=_date(a["decided_at"]),
            decision_comment=a["decision_comment"],
            history=a["history"],
            created_at=_date(a["created_at"]),
        )
        acc.reserves = [
            AcceptanceReserve(
                id=uuid.UUID(r["id"]),
                position=r["position"],
                label=r["label"],
                severity=r["severity"],
                due_at=_date(r["due_at"]),
                created_by=keep(r["created_by"]),
                created_at=_date(r["created_at"]),
                lifted_by=keep(r["lifted_by"]),
                lifted_at=_date(r["lifted_at"]),
                lift_comment=r["lift_comment"],
            )
            for r in a["reserves"]
        ]
        db.add(acc)


def people_in(rows: list[dict]) -> set[uuid.UUID]:
    """Comptes cités par des recettes photographiées, pour vérifier qu'ils existent encore."""
    out: set[uuid.UUID] = set()
    for a in rows:
        for v in (a["requested_by"], a["decided_by"], *a["validators"]):
            if v:
                out.add(uuid.UUID(v))
        for r in a["reserves"]:
            for v in (r["created_by"], r["lifted_by"]):
                if v:
                    out.add(uuid.UUID(v))
    return out
