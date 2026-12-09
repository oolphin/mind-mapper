"""Corbeille : ce qui est supprimé par erreur peut revenir.

Deux niveaux :

- une tâche supprimée de la carte (avec ses sous-tâches) est photographiée dans node_trash
  avant d'être effacée. La restauration remet les mêmes lignes, avec les mêmes identifiants ;
- une intervention supprimée est seulement marquée (project.deleted_at). Elle disparaît des
  listes et de toutes les routes, et revient telle quelle si on la restaure.

Passé le délai de conservation réglé par l'administrateur (30 jours par défaut), la purge
efface pour de bon. Elle tourne à la lecture de la liste des interventions et de la corbeille :
pas de tâche planifiée à installer.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import acceptance, custom, timesheet
from .models import (
    Assignment,
    Baseline,
    ChecklistItem,
    Incident,
    NodeAssignee,
    NodeComment,
    NodeDependency,
    NodeKind,
    NodeStatus,
    NodeTeam,
    NodeTrash,
    PlanNode,
    Project,
    Team,
    TimeEntry,
    User,
)

FORMAT = 1
NODE_COLUMNS = (
    "id",
    "parent_id",
    "position",
    "x",
    "y",
    "kind",
    "title",
    "description",
    "status",
    "due_at",
    "is_key_point",
    "weight",
    "start_at",
    "duration_min",
    "rollback_plan",
    "rollback_min",
    "is_no_return",
    "moscow",
    "color",
    "cost_planned",
    "cost_actual",
    "checklist_columns",
    "version",
    "created_at",
)
ITEM_COLUMNS = (
    "id",
    "node_id",
    "position",
    "label",
    "is_done",
    "is_blocking",
    "done_by",
    "done_at",
    "created_at",
    "check_kind",
    "check_target",
    "check_port",
    "check_expect",
    "cells",
)


def _out(v):
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat()
    if hasattr(v, "value"):  # énumérations
        return v.value
    return v


def _uuid(v) -> uuid.UUID | None:
    return uuid.UUID(v) if v else None


def _date(v) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


async def retention_days(db: AsyncSession) -> int:
    return (await custom.load(db, "trash")).days


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def purge_date(deleted_at: datetime, days: int) -> datetime:
    return _aware(deleted_at) + timedelta(days=days)


def subtree(rows: list[tuple], root: uuid.UUID) -> list[uuid.UUID]:
    """Identifiants du sous-arbre, parents avant enfants."""
    children: dict = {}
    for nid, parent in rows:
        children.setdefault(parent, []).append(nid)
    out, todo = [], [root]
    while todo:
        cur = todo.pop(0)
        out.append(cur)
        todo.extend(children.get(cur, []))
    return out


async def snapshot(db: AsyncSession, project_id: uuid.UUID, ids: list[uuid.UUID]) -> dict:
    """Photographie des lignes rattachées aux tâches, avant leur suppression."""
    nodes = {n.id: n for n in (await db.execute(select(PlanNode).where(PlanNode.id.in_(ids)))).scalars().all()}
    deps = (
        await db.execute(
            select(NodeDependency).where(NodeDependency.node_id.in_(ids) | NodeDependency.depends_on_id.in_(ids))
        )
    ).scalars()
    incidents = (await db.execute(select(Incident.id, Incident.node_id).where(Incident.node_id.in_(ids)))).all()
    times = (await db.execute(select(TimeEntry.id, TimeEntry.node_id).where(TimeEntry.node_id.in_(ids)))).all()
    out_nodes, items, assignees, assignments, node_teams = [], [], [], [], []
    for nid in ids:
        n = nodes[nid]
        out_nodes.append({c: _out(getattr(n, c)) for c in NODE_COLUMNS})
        items += [{c: _out(getattr(i, c)) for c in ITEM_COLUMNS} for i in n.checklist]
        assignees += [{"node_id": str(nid), "user_id": str(a.user_id), "is_lead": a.is_lead} for a in n.assignees]
        node_teams += [{"node_id": str(nid), "team_id": str(t.team_id)} for t in n.teams]
        if n.assignment is not None:
            assignments.append(
                {
                    "node_id": str(nid),
                    "team_id": _out(n.assignment.team_id),
                    "user_id": _out(n.assignment.user_id),
                }
            )
    return {
        "format": FORMAT,
        "nodes": out_nodes,
        "checklist": items,
        "assignees": assignees,
        "assignments": assignments,
        "teams": node_teams,
        "dependencies": [{"node_id": str(d.node_id), "depends_on_id": str(d.depends_on_id)} for d in deps],
        "incidents": [{"id": str(i), "node_id": str(n)} for i, n in incidents],
        # Le temps passé reste sur l'intervention pendant que la tâche est à la corbeille.
        "time": [{"id": str(i), "node_id": str(n)} for i, n in times],
        "acceptances": await acceptance.snapshot(db, ids),
    }


async def remove_nodes(db: AsyncSession, ids: list[uuid.UUID]) -> None:
    """Efface le sous-arbre, le plus profond d'abord, sans compter sur les cascades de la base."""
    await acceptance.remove(db, ids)
    for nid in reversed(ids):
        await db.execute(
            delete(NodeDependency).where((NodeDependency.node_id == nid) | (NodeDependency.depends_on_id == nid))
        )
        await db.execute(delete(Assignment).where(Assignment.node_id == nid))
        await db.execute(delete(NodeAssignee).where(NodeAssignee.node_id == nid))
        await db.execute(delete(NodeTeam).where(NodeTeam.node_id == nid))
        await db.execute(delete(ChecklistItem).where(ChecklistItem.node_id == nid))
        await db.execute(update(Incident).where(Incident.node_id == nid).values(node_id=None))
        await db.execute(update(TimeEntry).where(TimeEntry.node_id == nid).values(node_id=None))
        await db.execute(delete(PlanNode).where(PlanNode.id == nid))


class RestoreConflict(Exception):
    pass


def _creates_loop(edges: set[tuple], node: uuid.UUID, before: uuid.UUID) -> bool:
    """Vrai si « node attend before » ferme une boucle avec les dépendances déjà là."""
    waits: dict = {}
    for n, d in edges:
        waits.setdefault(n, []).append(d)
    seen, todo = set(), [before]
    while todo:
        cur = todo.pop()
        if cur == node:
            return True
        if cur not in seen:
            seen.add(cur)
            todo.extend(waits.get(cur, []))
    return False


async def _legacy_spent(db: AsyncSession, project_id: uuid.UUID, payload: dict, people: set) -> None:
    """Tâche mise à la corbeille quand le temps passé était un simple champ (module Coûts, avant la
    feuille de temps) : ce temps revient en saisies, une par personne affectée, comme à la migration."""
    for n in payload["nodes"]:
        spent = n.get("spent_min")
        if not spent or spent <= 0:
            continue
        nid = uuid.UUID(n["id"])
        who = [
            uuid.UUID(a["user_id"])
            for a in sorted(payload["assignees"], key=lambda a: not a["is_lead"])
            if a["node_id"] == n["id"] and uuid.UUID(a["user_id"]) in people
        ]
        last = (_date(n.get("due_at")) or _date(n.get("start_at")) or datetime.now(UTC)).date()
        for uid in who:
            for day, minutes in timesheet.split_minutes(int(spent), last):
                db.add(
                    TimeEntry(
                        project_id=project_id,
                        node_id=nid,
                        node_title=n["title"][:200],
                        user_id=uid,
                        day=day,
                        minutes=minutes,
                    )
                )


async def restore_nodes(db: AsyncSession, project_id: uuid.UUID, payload: dict) -> tuple[int, list[str]]:
    """Remet les tâches photographiées. Renvoie le nombre de tâches et les remarques éventuelles.

    Ce qui a disparu entre-temps est laissé de côté avec une remarque : un parent supprimé
    (la tâche revient à la racine), une personne supprimée, une dépendance vers une tâche
    effacée ou qui fermerait une boucle.
    """
    notes: list[str] = []
    nodes = payload["nodes"]
    ids = [uuid.UUID(n["id"]) for n in nodes]
    if (await db.execute(select(PlanNode.id).where(PlanNode.id.in_(ids)))).first():
        raise RestoreConflict("Cette tâche est déjà sur la carte")
    present = set((await db.execute(select(PlanNode.id).where(PlanNode.project_id == project_id))).scalars().all())
    restored = set(ids)

    root = nodes[0]
    root_parent = _uuid(root["parent_id"])
    if root_parent is not None and root_parent not in present:
        notes.append("La tâche parente n'existe plus : la tâche revient à la racine de la carte")
        root_parent = None

    people = set(
        (
            await db.execute(
                select(User.id).where(
                    User.id.in_(
                        {uuid.UUID(a["user_id"]) for a in payload["assignees"]}
                        | {uuid.UUID(i["done_by"]) for i in payload["checklist"] if i["done_by"]}
                        | {uuid.UUID(a["user_id"]) for a in payload["assignments"] if a["user_id"]}
                        | acceptance.people_in(payload.get("acceptances", []))
                    ),
                    User.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    need_teams = payload["assignments"] or payload.get("teams")
    teams = set((await db.execute(select(Team.id))).scalars().all()) if need_teams else set()

    for i, n in enumerate(nodes):
        db.add(
            PlanNode(
                id=uuid.UUID(n["id"]),
                project_id=project_id,
                parent_id=root_parent if i == 0 else _uuid(n["parent_id"]),
                position=n["position"],
                x=n["x"] if i or root_parent == _uuid(root["parent_id"]) else None,
                y=n["y"] if i or root_parent == _uuid(root["parent_id"]) else None,
                kind=NodeKind(n["kind"]),
                title=n["title"],
                description=n["description"],
                status=NodeStatus(n["status"]),
                due_at=_date(n["due_at"]),
                is_key_point=n["is_key_point"],
                # Les tâches mises à la corbeille avant l'arrivée du poids n'en ont pas.
                weight=n.get("weight", 1),
                # .get : les tâches mises à la corbeille avant le planning n'ont pas ces champs.
                start_at=_date(n.get("start_at")),
                duration_min=n.get("duration_min"),
                rollback_plan=n.get("rollback_plan"),
                rollback_min=n.get("rollback_min"),
                is_no_return=bool(n.get("is_no_return", False)),
                moscow=n.get("moscow"),
                color=n.get("color"),
                cost_planned=n.get("cost_planned"),
                cost_actual=n.get("cost_actual"),
                checklist_columns=n.get("checklist_columns"),
                version=n["version"] + 1,
                created_at=_date(n["created_at"]),
            )
        )
        # Parent inséré avant ses enfants : la clé étrangère est vérifiée ligne à ligne.
        await db.flush()

    for it in payload["checklist"]:
        done_by = _uuid(it["done_by"])
        db.add(
            ChecklistItem(
                id=uuid.UUID(it["id"]),
                node_id=uuid.UUID(it["node_id"]),
                position=it["position"],
                label=it["label"],
                is_done=it["is_done"],
                is_blocking=it["is_blocking"],
                done_by=done_by if done_by in people else None,
                done_at=_date(it["done_at"]),
                created_at=_date(it["created_at"]),
                # Absents des tâches mises à la corbeille avant les vérifications automatiques
                check_kind=it.get("check_kind"),
                check_target=it.get("check_target"),
                check_port=it.get("check_port"),
                check_expect=it.get("check_expect"),
                cells=it.get("cells"),
            )
        )
    gone = 0
    for a in payload["assignees"]:
        if uuid.UUID(a["user_id"]) in people:
            db.add(NodeAssignee(node_id=uuid.UUID(a["node_id"]), user_id=uuid.UUID(a["user_id"]), is_lead=a["is_lead"]))
        else:
            gone += 1
    if gone:
        notes.append("Personnes supprimées depuis, non réaffectées : {n}".replace("{n}", str(gone)))
    for a in payload["assignments"]:
        team, user = _uuid(a["team_id"]), _uuid(a["user_id"])
        if (team and team in teams) or (user and user in people):
            db.add(Assignment(node_id=uuid.UUID(a["node_id"]), team_id=team, user_id=user))
    # .get : les tâches mises à la corbeille avant les équipes n'ont pas cette liste.
    for nt in payload.get("teams", []):
        if uuid.UUID(nt["team_id"]) in teams:
            db.add(NodeTeam(node_id=uuid.UUID(nt["node_id"]), team_id=uuid.UUID(nt["team_id"])))

    edges = {
        (n, d)
        for n, d in (
            await db.execute(
                select(NodeDependency.node_id, NodeDependency.depends_on_id)
                .join(PlanNode, PlanNode.id == NodeDependency.node_id)
                .where(PlanNode.project_id == project_id)
            )
        ).all()
    }
    skipped = 0
    for d in payload["dependencies"]:
        node, before = uuid.UUID(d["node_id"]), uuid.UUID(d["depends_on_id"])
        known = restored | present
        if node not in known or before not in known or (node, before) in edges or _creates_loop(edges, node, before):
            skipped += 1
            continue
        edges.add((node, before))
        db.add(NodeDependency(node_id=node, depends_on_id=before))
    if skipped:
        notes.append("Dépendances non remises (tâche effacée ou boucle) : {n}".replace("{n}", str(skipped)))

    for inc in payload["incidents"]:
        await db.execute(
            update(Incident)
            .where(Incident.id == uuid.UUID(inc["id"]), Incident.project_id == project_id, Incident.node_id.is_(None))
            .values(node_id=uuid.UUID(inc["node_id"]))
        )
    # .get : les tâches mises à la corbeille avant le temps passé n'ont pas cette liste.
    for te in payload.get("time", []):
        await db.execute(
            update(TimeEntry)
            .where(TimeEntry.id == uuid.UUID(te["id"]), TimeEntry.project_id == project_id, TimeEntry.node_id.is_(None))
            .values(node_id=uuid.UUID(te["node_id"]))
        )
    await _legacy_spent(db, project_id, payload, people)
    # .get : les tâches mises à la corbeille avant la recette n'ont pas cette liste.
    await acceptance.restore(db, project_id, payload.get("acceptances", []), people)
    return len(nodes), notes


async def purge_expired(db: AsyncSession) -> int:
    """Efface pour de bon ce qui a passé le délai de conservation. Renvoie le nombre d'éléments."""
    cutoff = datetime.now(UTC) - timedelta(days=await retention_days(db))
    old = (
        (await db.execute(select(Project.id).where(Project.deleted_at.is_not(None), Project.deleted_at < cutoff)))
        .scalars()
        .all()
    )
    for pid in old:
        await purge_project(db, pid)
    # Commentaires des tâches qui partent pour de bon (ils attendaient une restauration).
    payloads = (await db.execute(select(NodeTrash.payload).where(NodeTrash.deleted_at < cutoff))).scalars().all()
    gone = [uuid.UUID(n["id"]) for p in payloads for n in (p or {}).get("nodes", []) if n.get("id")]
    if gone:
        await db.execute(delete(NodeComment).where(NodeComment.node_id.in_(gone)))
    res = await db.execute(delete(NodeTrash).where(NodeTrash.deleted_at < cutoff))
    count = len(old) + (res.rowcount or 0)
    if count:
        await db.commit()
    return count


async def purge_project(db: AsyncSession, project_id: uuid.UUID) -> None:
    """Suppression définitive : les tables liées partent en cascade (ON DELETE CASCADE)."""
    rows = (await db.execute(select(PlanNode.id, PlanNode.parent_id).where(PlanNode.project_id == project_id))).all()
    roots = [nid for nid, parent in rows if parent is None]
    for r in roots:
        await remove_nodes(db, subtree(rows, r))
    await db.execute(delete(NodeTrash).where(NodeTrash.project_id == project_id))
    await acceptance.remove_project(db, project_id)
    await db.execute(delete(TimeEntry).where(TimeEntry.project_id == project_id))
    await db.execute(delete(Baseline).where(Baseline.project_id == project_id))
    await db.execute(delete(Project).where(Project.id == project_id))
