"""Flux d'agenda (iCalendar, RFC 5545) : les tâches et jalons dans Outlook, Google Agenda, Thunderbird…

Deux sortes d'abonnements :
- « mine » : les tâches confiées à la personne, dans toutes les interventions où elle a un rôle ;
- « project » : toute une intervention (tâches, jalons, fenêtre d'intervention).

Dates retenues pour une tâche :
- si l'intervention a une fenêtre ou des dates de début posées, celles de la chronologie
  (même calcul que l'onglet Chronologie : début au plus tôt et durée) ;
- sinon son échéance seule, en événement ponctuel. Une tâche sans aucune date n'apparaît pas.

Les heures sont écrites en UTC (suffixe Z) : chaque agenda les affiche dans son propre fuseau,
sans bloc VTIMEZONE à maintenir. L'identifiant (UID) d'un événement est celui de la tâche,
si bien qu'une tâche replanifiée se déplace dans l'agenda au lieu d'y apparaître deux fois.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from . import notify, schedule
from .models import Assignment, NodeAssignee, NodeDependency, NodeKind, PlanNode, Project, User

MAX_EVENTS = 5000

LABELS = {
    "fr": {
        "mine": "Mes tâches",
        "intervention": "Intervention",
        "phase": "Phase",
        "status": "Statut",
        "people": "Intervenants",
        "checklist": "Check-list",
        "due": "Échéance",
        "window": "Fenêtre d'intervention",
        "rollback": "Limite de retour arrière",
        "no_return": "Point de non-retour",
        "open": "Ouvrir",
        "st": {"a_faire": "à faire", "en_cours": "en cours", "termine": "terminé", "bloque": "bloqué"},
    },
    "en": {
        "mine": "My tasks",
        "intervention": "Intervention",
        "phase": "Phase",
        "status": "Status",
        "people": "Assignees",
        "checklist": "Checklist",
        "due": "Due",
        "window": "Intervention window",
        "rollback": "Rollback deadline",
        "no_return": "Point of no return",
        "open": "Open",
        "st": {"a_faire": "to do", "en_cours": "in progress", "termine": "done", "bloque": "blocked"},
    },
}


@dataclass
class Options:
    tasks: bool = True
    milestones: bool = True
    done: bool = True
    window: bool = True
    # Rappel en minutes avant le début (0 : aucun)
    alarm: int = 0

    @classmethod
    def of(cls, raw: dict | None) -> "Options":
        raw = raw or {}
        return cls(
            tasks=bool(raw.get("tasks", True)),
            milestones=bool(raw.get("milestones", True)),
            done=bool(raw.get("done", True)),
            window=bool(raw.get("window", True)),
            alarm=max(0, min(int(raw.get("alarm") or 0), 10080)),
        )


@dataclass
class Event:
    uid: str
    start: datetime
    end: datetime
    summary: str
    description: str = ""
    url: str = ""
    category: str = ""
    stamp: datetime | None = None
    transparent: bool = False


# --- Écriture du fichier ----------------------------------------------------------------------


def escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")
    ).replace("\r", "")


def fold(line: str) -> str:
    """Lignes de 75 octets au plus, la suite commençant par une espace (sans couper un caractère)."""
    data = line.encode()
    if len(data) <= 75:
        return line
    parts, cur, size = [], "", 0
    limit = 75
    for ch in line:
        n = len(ch.encode())
        if size + n > limit:
            parts.append(cur)
            cur, size, limit = "", 0, 74
        cur += ch
        size += n
    parts.append(cur)
    return "\r\n ".join(parts)


def stamp(dt: datetime) -> str:
    return schedule.aware(dt).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def render(name: str, events: list[Event], *, now: datetime, alarm: int = 0) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//LAB-INF0//Mind Mapper//FR",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape(name)}",
        "X-PUBLISHED-TTL:PT1H",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
    ]
    for e in events[:MAX_EVENTS]:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e.uid}",
            f"DTSTAMP:{stamp(now)}",
            f"DTSTART:{stamp(e.start)}",
            f"DTEND:{stamp(max(e.end, e.start))}",
            f"SUMMARY:{escape(e.summary)}",
        ]
        if e.stamp:
            lines.append(f"LAST-MODIFIED:{stamp(e.stamp)}")
        if e.description:
            lines.append(f"DESCRIPTION:{escape(e.description)}")
        if e.url:
            lines.append(f"URL:{e.url}")
        if e.category:
            lines.append(f"CATEGORIES:{escape(e.category)}")
        lines.append("TRANSP:TRANSPARENT" if e.transparent else "TRANSP:OPAQUE")
        lines.append("STATUS:CONFIRMED")
        if alarm and not e.transparent:
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{escape(e.summary)}",
                f"TRIGGER:-PT{alarm}M",
                "END:VALARM",
            ]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(x) for x in lines) + "\r\n"


# --- Collecte ---------------------------------------------------------------------------------


async def _plan(db: AsyncSession, project: Project) -> tuple[list[PlanNode], dict[uuid.UUID, dict]]:
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == project.id))).scalars().all())
    timed: dict[uuid.UUID, dict] = {}
    if project.window_start or any(n.start_at for n in nodes):
        ids = [n.id for n in nodes]
        deps = (
            (
                await db.execute(
                    select(NodeDependency.node_id, NodeDependency.depends_on_id).where(NodeDependency.node_id.in_(ids))
                )
            ).all()
            if ids
            else []
        )
        sched = schedule.compute(project, nodes, [tuple(d) for d in deps])
        timed = {it["id"]: it for it in sched["items"]}
    return nodes, timed


def _path(n: PlanNode, by_id: dict[uuid.UUID, PlanNode]) -> list[str]:
    out, cur = [], n.parent_id
    while cur in by_id and len(out) < 20:
        out.insert(0, by_id[cur].title)
        cur = by_id[cur].parent_id
    return out


def _events_for(
    project: Project,
    nodes: list[PlanNode],
    timed: dict[uuid.UUID, dict],
    keep: set[uuid.UUID] | None,
    opts: Options,
    lang: str,
    names: dict[uuid.UUID, str],
    link: str,
) -> list[Event]:
    L = LABELS.get(lang, LABELS["fr"])
    by_id = {n.id: n for n in nodes}
    parents = {n.parent_id for n in nodes if n.parent_id}
    out: list[Event] = []
    for n in nodes:
        if keep is not None and n.id not in keep:
            continue
        is_ms = n.kind == NodeKind.jalon
        if (is_ms and not opts.milestones) or (not is_ms and not opts.tasks):
            continue
        # Les phases (et tâches qui ont des sous-tâches) couvrent leurs sous-tâches : on ne les met pas.
        if n.id in parents and keep is None:
            continue
        if n.status.value == "termine" and not opts.done:
            continue
        it = timed.get(n.id)
        due = schedule.aware(n.due_at)
        if it and it.get("start") and it.get("end"):
            start, end = schedule.aware(it["start"]), schedule.aware(it["end"])
        elif due:
            start = end = due
        else:
            continue
        mark = "✓ " if n.status.value == "termine" else ("⛔ " if n.status.value == "bloque" else "")
        diamond = "◆ " if is_ms else ""
        people = [names[a.user_id] for a in n.assignees if a.user_id in names]
        sep = " : " if lang == "fr" else ": "
        desc = [f"{L['intervention']}{sep}{project.code} · {project.title}"]
        path = _path(n, by_id)
        if path:
            desc.append(f"{L['phase']}{sep}{' › '.join(path)}")
        desc.append(f"{L['status']}{sep}{L['st'][n.status.value]}")
        if people:
            desc.append(f"{L['people']}{sep}{', '.join(people)}")
        if n.checklist:
            done = sum(1 for c in n.checklist if c.is_done)
            desc.append(f"{L['checklist']}{sep}{done}/{len(n.checklist)}")
        if due and (it and it.get("start")):
            desc.append(f"{L['due']}{sep}{stamp(due)}")
        if n.description:
            desc += ["", n.description.strip()[:2000]]
        if link:
            desc += ["", f"{L['open']}{sep}{link}"]
        out.append(
            Event(
                uid=f"{n.id}@mind-mapper",
                start=start,
                end=end,
                summary=f"{mark}{diamond}[{project.code}] {n.title}",
                description="\n".join(desc),
                url=link,
                category=project.code,
                stamp=n.updated_at,
                transparent=is_ms,
            )
        )
    if opts.window and keep is None:
        ws, we = schedule.aware(project.window_start), schedule.aware(project.window_end)
        if ws and we and we > ws:
            out.append(
                Event(
                    uid=f"{project.id}-fenetre@mind-mapper",
                    start=ws,
                    end=we,
                    summary=f"[{project.code}] {L['window']}",
                    description=f"{project.code} · {project.title}" + (f"\n\n{link}" if link else ""),
                    url=link,
                    category=project.code,
                    stamp=project.updated_at,
                )
            )
        rb = schedule.aware(project.rollback_deadline)
        if rb:
            out.append(
                Event(
                    uid=f"{project.id}-retour@mind-mapper",
                    start=rb,
                    end=rb,
                    summary=f"[{project.code}] {L['rollback']}",
                    description=f"{project.code} · {project.title}",
                    url=link,
                    category=project.code,
                    stamp=project.updated_at,
                    transparent=True,
                )
            )
    return out


async def _names(db: AsyncSession, nodes: list[PlanNode]) -> dict[uuid.UUID, str]:
    ids = {a.user_id for n in nodes for a in n.assignees}
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())


async def project_feed(db: AsyncSession, project: Project, opts: Options, lang: str, cfg: notify.Config) -> list[Event]:
    nodes, timed = await _plan(db, project)
    return _events_for(project, nodes, timed, None, opts, lang, await _names(db, nodes), notify.link(cfg, project.id))


async def my_feed(
    db: AsyncSession, user: User, projects: list[Project], opts: Options, lang: str, cfg: notify.Config
) -> list[Event]:
    if not projects:
        return []
    pids = [p.id for p in projects]
    mine = select(NodeAssignee.node_id).where(NodeAssignee.user_id == user.id)
    solo = select(Assignment.node_id).where(Assignment.user_id == user.id)
    q = select(PlanNode.id).where(PlanNode.project_id.in_(pids), or_(PlanNode.id.in_(mine), PlanNode.id.in_(solo)))
    keep = set((await db.execute(q)).scalars().all())
    out: list[Event] = []
    for p in projects:
        nodes, timed = await _plan(db, p)
        if not any(n.id in keep for n in nodes):
            continue
        out += _events_for(p, nodes, timed, keep, opts, lang, await _names(db, nodes), notify.link(cfg, p.id))
    return out
