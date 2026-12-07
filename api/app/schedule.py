"""Chronologie d'une intervention, calculée à partir de la carte.

Chaque tâche « feuille » (sans sous-tâche) a une durée. Les phases couvrent leurs sous-tâches.
Une dépendance posée sur une phase vaut pour toutes ses sous-tâches : « la phase B attend la
phase A » veut dire que chaque tâche de B attend la fin de chaque tâche de A.

On fait le calcul classique en deux passes :
- au plus tôt, en avançant dans l'ordre des dépendances ;
- au plus tard, en reculant depuis la fin de l'intervention.
La marge d'une tâche est l'écart entre les deux. Une tâche sans marge est sur le chemin
critique : si elle glisse, toute l'intervention finit plus tard.

Le point de non-retour est la première tâche marquée comme telle. Tout ce qui se termine avant
lui peut encore être défait ; le plan de retour arrière liste ces tâches dans l'ordre inverse.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from .models import NodeKind, NodeStatus, PlanNode, Project

# Durée prise quand la tâche n'en a pas : une heure pour une tâche, rien pour un jalon.
DEFAULT_MIN = {NodeKind.tache: 60, NodeKind.phase: 60, NodeKind.jalon: 0}


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _minutes(delta: timedelta) -> int:
    return round(delta.total_seconds() / 60)


@dataclass
class Item:
    node: PlanNode
    level: int
    leaf: bool
    duration: int = 0
    estimated: bool = False
    start: datetime | None = None
    end: datetime | None = None
    # Moment à partir duquel les tâches suivantes peuvent démarrer (différent de end pour une tâche finie).
    release: datetime | None = None
    late_start: datetime | None = None
    slack: int = 0
    critical: bool = False
    preds: set = field(default_factory=set)


def compute(
    project: Project,
    nodes: list[PlanNode],
    deps: list[tuple[uuid.UUID, uuid.UUID]],
    now: datetime | None = None,
    from_now: bool = False,
) -> dict:
    now = aware(now) or datetime.now(UTC)
    by_id = {n.id: n for n in nodes}
    children: dict = defaultdict(list)
    for n in nodes:
        children[n.parent_id if n.parent_id in by_id else None].append(n)
    for kids in children.values():
        kids.sort(key=lambda n: (n.position, n.title))

    # Ordre d'affichage : celui de la carte, phase puis ses tâches.
    items: dict[uuid.UUID, Item] = {}
    order: list[uuid.UUID] = []

    def walk(parent, level):
        for n in children.get(parent, []):
            items[n.id] = Item(node=n, level=level, leaf=not children.get(n.id))
            order.append(n.id)
            walk(n.id, level + 1)

    walk(None, 0)

    def leaves_under(nid) -> list:
        out, todo = [], [nid]
        while todo:
            cur = todo.pop()
            if items[cur].leaf:
                out.append(cur)
            todo.extend(k.id for k in children.get(cur, []))
        return out

    def ancestors(nid) -> list:
        out, cur = [], by_id[nid].parent_id
        while cur in by_id:
            out.append(cur)
            cur = by_id[cur].parent_id
        return out

    waits_for: dict = defaultdict(set)
    for node_id, before_id in deps:
        if node_id in items and before_id in items:
            waits_for[node_id].add(before_id)

    leaves = [i for i in order if items[i].leaf]
    for lid in leaves:
        it = items[lid]
        n = it.node
        if n.duration_min is not None:
            it.duration = n.duration_min
        else:
            it.duration = DEFAULT_MIN[n.kind]
            it.estimated = n.kind != NodeKind.jalon
        for holder in [lid, *ancestors(lid)]:
            for before in waits_for.get(holder, ()):
                it.preds.update(x for x in leaves_under(before) if x != lid)

    # Départ des tâches sans date : la fenêtre prévue, sinon la première date posée, sinon maintenant.
    fixed = [aware(items[i].node.start_at) for i in order if items[i].node.start_at]
    origin = aware(project.window_start) or (min(fixed) if fixed else None)
    if origin is None:
        origin = now.replace(minute=0, second=0, microsecond=0)
    starts_from_now = from_now and now > origin

    # Ordre topologique (Kahn). Une boucle passée par l'héritage des phases est cassée et signalée.
    succs: dict = defaultdict(set)
    indeg = {lid: 0 for lid in leaves}
    for lid in leaves:
        for p in items[lid].preds:
            succs[p].add(lid)
            indeg[lid] += 1
    ready = [lid for lid in leaves if indeg[lid] == 0]
    topo: list = []
    while ready:
        cur = ready.pop(0)
        topo.append(cur)
        for s in sorted(succs[cur], key=order.index):
            indeg[s] -= 1
            if indeg[s] == 0:
                ready.append(s)
    loop = len(topo) < len(leaves)
    if loop:
        topo += [lid for lid in leaves if lid not in topo]

    # Au plus tôt.
    for lid in topo:
        it = items[lid]
        n = it.node
        # Une date posée sur la tâche passe avant le début de la fenêtre (préparation faite les jours d'avant).
        start = aware(n.start_at) if n.start_at else origin
        for p in it.preds:
            if items[p].release is not None:
                start = max(start, items[p].release)
        end = start + timedelta(minutes=it.duration)
        release = end
        if starts_from_now:
            if n.status == NodeStatus.termine:
                release = start
            elif n.status == NodeStatus.en_cours:
                end = max(end, now)
                release = end
            else:
                start = max(start, now)
                end = start + timedelta(minutes=it.duration)
                release = end
        it.start, it.end, it.release = start, end, release

    finish = max((items[lid].end for lid in leaves), default=origin)
    first = min((items[lid].start for lid in leaves), default=origin)

    # Avec une fenêtre, ce qui est volontairement prévu après elle (date de début posée après sa
    # fin, comme la livraison des plans le lendemain) ne fixe pas la fin de l'intervention.
    window_end = aware(project.window_end)

    def after_window(lid) -> bool:
        start_at = aware(items[lid].node.start_at)
        return bool(window_end and start_at and start_at >= window_end)

    work = [lid for lid in leaves if not after_window(lid)]
    work_end = max((items[lid].end for lid in work), default=finish)

    # Au plus tard, en remontant depuis la fin.
    for lid in reversed(topo):
        it = items[lid]
        if after_window(lid):
            it.late_start, it.slack, it.critical = it.start, 0, False
            continue
        lf = work_end
        for s in succs[lid]:
            if items[s].late_start is not None:  # None : boucle, successeur pas encore vu
                lf = min(lf, items[s].late_start)
        it.late_start = lf - (it.end - it.start)
        it.slack = max(0, _minutes(it.late_start - it.start))
        done = starts_from_now and it.node.status == NodeStatus.termine
        it.critical = not done and _minutes(it.late_start - it.start) <= 0

    # Les phases couvrent leurs sous-tâches.
    for nid in reversed(order):
        it = items[nid]
        if it.leaf:
            continue
        kids = [items[k.id] for k in children[nid]]
        it.start = min(k.start for k in kids)
        it.end = max(k.end for k in kids)
        it.duration = _minutes(it.end - it.start)
        it.slack = min(k.slack for k in kids)
        it.critical = any(k.critical for k in kids)

    # Retard par rapport aux échéances posées sur la carte.
    late = []
    for nid in order:
        it = items[nid]
        due = aware(it.node.due_at)
        if due and it.end > due and it.node.status != NodeStatus.termine:
            late.append({"id": nid, "title": it.node.title, "minutes": _minutes(it.end - due)})

    # Dépassement de la fenêtre par ce qui devait y tenir.
    overrun = max(0, _minutes(work_end - window_end)) if window_end else 0

    # Chemin critique : on part de la tâche qui finit en dernier et on remonte la tâche
    # critique qui la retient, jusqu'au début.
    path: list = []
    critical_leaves = [lid for lid in leaves if items[lid].critical]
    if critical_leaves:
        cur = max(critical_leaves, key=lambda x: (items[x].end, -order.index(x)))
        while cur is not None:
            path.append(cur)
            holders = [p for p in items[cur].preds if items[p].critical and items[p].release == items[cur].start]
            cur = max(holders, key=lambda x: (items[x].end, -order.index(x))) if holders else None
        path.reverse()

    no_return = _no_return(project, items, order, leaves, window_end)

    def out(nid):
        it = items[nid]
        n = it.node
        return {
            "id": nid,
            "parent_id": n.parent_id,
            "kind": n.kind.value,
            "title": n.title,
            "status": n.status.value,
            "level": it.level,
            "start": it.start,
            "end": it.end,
            "duration_min": it.duration,
            "estimated": it.estimated,
            "slack_min": it.slack,
            "critical": it.critical,
            "due_at": n.due_at,
            "is_no_return": n.is_no_return,
            "has_rollback": bool((n.rollback_plan or "").strip()),
        }

    warnings = []
    if loop:
        warnings.append("loop")
    if overrun:
        warnings.append("overrun")
    if late:
        warnings.append("late")
    warnings += no_return.pop("warnings")
    estimated = sum(1 for lid in leaves if items[lid].estimated)
    if estimated:
        warnings.append("estimated")

    return {
        "now": now,
        "from_now": starts_from_now,
        "start": first,
        "end": finish,
        "work_end": work_end,
        "window_start": aware(project.window_start),
        "window_end": window_end,
        "rollback_deadline": aware(project.rollback_deadline),
        "overrun_min": overrun,
        "estimated_count": estimated,
        "items": [out(i) for i in order],
        "critical_path": path,
        "late": late,
        "no_return": no_return,
        "warnings": warnings,
    }


def _no_return(project: Project, items: dict, order: list, leaves: list, window_end: datetime | None) -> dict:
    marked = [i for i in order if items[i].node.is_no_return]
    warnings: list[str] = []
    if not marked:
        return {
            "at": None,
            "node_ids": [],
            "rollback": [],
            "rollback_min": 0,
            "decision_limit": None,
            "missing": 0,
            "warnings": warnings,
        }
    at = min(items[i].start for i in marked)
    # À défaire si on renonce au point de non-retour : ce qui est fini avant, du plus récent au plus
    # ancien. Avec une fenêtre, la préparation des jours d'avant n'est pas à défaire, sauf si une
    # étape de retour arrière y est écrite.
    window_start = aware(project.window_start)

    def concerned(lid) -> bool:
        it = items[lid]
        if it.end > at or it.node.kind == NodeKind.jalon:
            return False
        return window_start is None or it.start >= window_start or bool((it.node.rollback_plan or "").strip())

    before = sorted(filter(concerned, leaves), key=lambda x: (items[x].end, order.index(x)), reverse=True)
    steps = []
    total = 0
    missing = 0
    for lid in before:
        n = items[lid].node
        text = (n.rollback_plan or "").strip()
        if not text:
            missing += 1
        total += n.rollback_min or 0
        steps.append(
            {
                "id": lid,
                "title": n.title,
                "status": n.status.value,
                "rollback_plan": text or None,
                "rollback_min": n.rollback_min,
            }
        )
    # Dernière heure à laquelle on peut encore décider de revenir en arrière en tenant dans la fenêtre.
    limit = window_end - timedelta(minutes=total) if window_end else None
    deadline = aware(project.rollback_deadline)
    if deadline and at > deadline:
        warnings.append("no_return_after_deadline")
    if limit and at > limit:
        warnings.append("rollback_too_long")
    if missing:
        warnings.append("rollback_missing")
    return {
        "at": at,
        "node_ids": marked,
        "rollback": steps,
        "rollback_min": total,
        "decision_limit": limit,
        "missing": missing,
        "warnings": warnings,
    }
