"""Temps passé : saisie sur une tâche, prévu / réel de l'intervention, feuille de temps d'une
personne, exports CSV et Excel. Les règles sont dans app/timesheet.py."""

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, teams
from .. import timesheet as ts
from ..db import get_db
from ..deps import client_ip, current_user, require
from ..models import NodeAssignee, NodeKind, NodeStatus, PlanNode, Project, TimeEntry, User
from ..security import Action
from .schedule import project_schedule

router = APIRouter(tags=["temps"])

Fmt = Literal["csv", "xlsx"]
Lang = Literal["fr", "en"]
MEDIA = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
# Une feuille de temps couvre au plus un trimestre et demi : au-delà, on exporte par morceaux.
MAX_SPAN = 100


class EntryIn(BaseModel):
    user_id: uuid.UUID | None = None
    day: date
    minutes: int = Field(gt=0, le=ts.MAX_DAY)
    note: str | None = Field(default=None, max_length=1000)


class EntryPatch(BaseModel):
    day: date | None = None
    minutes: int | None = Field(default=None, gt=0, le=ts.MAX_DAY)
    note: str | None = Field(default=None, max_length=1000)


class CellIn(BaseModel):
    node_id: uuid.UUID
    day: date
    # 0 efface la case
    minutes: int = Field(ge=0, le=ts.MAX_DAY)
    note: str | None = Field(default=None, max_length=1000)


class EntryOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    node_id: uuid.UUID | None
    node_title: str
    user_id: uuid.UUID
    display_name: str
    day: date
    minutes: int
    note: str | None
    can_edit: bool


class NodeTime(BaseModel):
    node_id: uuid.UUID
    planned_min: int
    spent_min: int


class PersonTime(BaseModel):
    user_id: uuid.UUID
    display_name: str
    minutes: int


class ProjectTime(BaseModel):
    entries: list[EntryOut]
    nodes: list[NodeTime]
    people: list[PersonTime]
    planned_min: int
    spent_min: int
    # Temps d'une tâche mise à la corbeille, toujours compté sur l'intervention
    orphan_min: int
    can_log: bool
    can_log_others: bool


class SheetCell(BaseModel):
    id: uuid.UUID
    minutes: int
    note: str | None


class SheetRow(BaseModel):
    project_id: uuid.UUID
    project_code: str
    project_title: str
    node_id: uuid.UUID | None
    node_title: str
    status: NodeStatus | None
    can_log: bool
    can_open: bool
    cells: dict[str, SheetCell]


class Sheet(BaseModel):
    person_id: uuid.UUID
    display_name: str
    start: date
    end: date
    rows: list[SheetRow]
    total_min: int


# --- Outils -----------------------------------------------------------------------------


async def _names(db: AsyncSession, ids: set) -> dict:
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())


async def _out(db: AsyncSession, viewer: User, entries: list[TimeEntry]) -> list[EntryOut]:
    names = await _names(db, {e.user_id for e in entries})
    cache: dict = {}
    out = []
    for e in entries:
        key = (e.project_id, e.user_id)
        if key not in cache:
            cache[key] = await ts.can_log(db, viewer, e.project_id, e.user_id)
        out.append(
            EntryOut(
                id=e.id,
                project_id=e.project_id,
                node_id=e.node_id,
                node_title=e.node_title,
                user_id=e.user_id,
                display_name=names.get(e.user_id, "?"),
                day=e.day,
                minutes=e.minutes,
                note=e.note,
                can_edit=cache[key],
            )
        )
    return out


async def _node(db: AsyncSession, project_id: uuid.UUID, node_id: uuid.UUID) -> PlanNode:
    node = await db.get(PlanNode, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(404, "Tâche introuvable")
    return node


async def _check(db: AsyncSession, viewer: User, project_id: uuid.UUID, person_id: uuid.UUID) -> None:
    if not await ts.can_log(db, viewer, project_id, person_id):
        raise HTTPException(403, "Vous ne pouvez pas saisir de temps pour cette personne")
    if not await ts.works_on(db, project_id, person_id):
        raise HTTPException(422, "Cette personne ne travaille pas sur cette intervention")


def _span(start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(UTC).date()
    start = start or today - timedelta(days=today.weekday())
    end = end or start + timedelta(days=6)
    if end < start:
        raise HTTPException(422, "La fin doit être après le début")
    if (end - start).days > MAX_SPAN:
        raise HTTPException(422, "Une feuille de temps couvre au plus 100 jours")
    return start, end


async def _record(db, user, request, action, e: TimeEntry, before=None):
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type="time_entry",
        object_id=e.id,
        before=before,
        after={
            "project_id": str(e.project_id),
            "node_id": str(e.node_id) if e.node_id else None,
            "user_id": str(e.user_id),
            "day": e.day.isoformat(),
            "minutes": e.minutes,
        },
    )


async def _add(db: AsyncSession, node: PlanNode, person: uuid.UUID, day: date, minutes: int, note, by) -> TimeEntry:
    e = (
        await db.execute(
            select(TimeEntry).where(TimeEntry.node_id == node.id, TimeEntry.user_id == person, TimeEntry.day == day)
        )
    ).scalar_one_or_none()
    note = (note or "").strip() or None
    if e is None:
        e = TimeEntry(
            project_id=node.project_id,
            node_id=node.id,
            node_title=node.title,
            user_id=person,
            day=day,
            minutes=minutes,
            note=note,
            created_by=by,
        )
        db.add(e)
    else:
        if e.minutes + minutes > ts.MAX_DAY:
            raise HTTPException(422, "Plus de 24 h sur une même journée")
        e.minutes += minutes
        if note:
            e.note = f"{e.note}\n{note}" if e.note else note
        e.node_title = node.title
    await db.flush()
    return e


# --- Intervention -----------------------------------------------------------------------


@router.get("/projects/{project_id}/time", response_model=ProjectTime)
async def project_time(
    project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    """Prévu et réel par tâche, temps par personne et toutes les saisies de l'intervention."""
    entries = list(
        (
            await db.execute(
                select(TimeEntry)
                .where(TimeEntry.project_id == project_id)
                .order_by(TimeEntry.day.desc(), TimeEntry.created_at.desc())
            )
        ).scalars()
    )
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == project_id))).scalars())
    sched = await project_schedule(db, project_id)
    plan = await ts.planned(db, sched)
    spent = ts.spent(entries, nodes)
    roots = [i["id"] for i in sched["items"] if i["level"] == 0]
    per: dict = {}
    for e in entries:
        per[e.user_id] = per.get(e.user_id, 0) + e.minutes
    names = await _names(db, set(per))
    role = await teams.role_on(db, project_id, user.id)
    bypass = teams.admin_bypass(user)
    return ProjectTime(
        entries=await _out(db, user, entries),
        nodes=[NodeTime(node_id=n.id, planned_min=plan.get(n.id, 0), spent_min=spent.get(n.id, 0)) for n in nodes],
        people=sorted(
            [PersonTime(user_id=k, display_name=names.get(k, "?"), minutes=v) for k, v in per.items()],
            key=lambda p: -p.minutes,
        ),
        planned_min=sum(plan.get(r, 0) for r in roots),
        spent_min=sum(e.minutes for e in entries),
        orphan_min=sum(e.minutes for e in entries if e.node_id is None),
        can_log=bypass or await ts.can_log(db, user, project_id, user.id),
        can_log_others=bypass or role is not None and role.value == "chef_projet",
    )


@router.post("/projects/{project_id}/nodes/{node_id}/time", response_model=EntryOut, status_code=201)
async def log_time(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: EntryIn,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Ajoute du temps passé sur une tâche. Le même jour, pour la même personne, les temps s'additionnent."""
    node = await _node(db, project_id, node_id)
    person = body.user_id or user.id
    await _check(db, user, project_id, person)
    if node.kind == NodeKind.jalon:
        raise HTTPException(422, "Un jalon ne reçoit pas de temps passé")
    e = await _add(db, node, person, body.day, body.minutes, body.note, user.id)
    await _record(db, user, request, "log_time", e)
    await db.commit()
    return (await _out(db, user, [e]))[0]


async def _entry(db: AsyncSession, viewer: User, project_id: uuid.UUID, entry_id: uuid.UUID) -> TimeEntry:
    e = await db.get(TimeEntry, entry_id)
    if e is None or e.project_id != project_id:
        raise HTTPException(404, "Saisie introuvable")
    if not await ts.can_log(db, viewer, project_id, e.user_id):
        raise HTTPException(403, "Vous ne pouvez pas modifier cette saisie")
    return e


@router.patch("/projects/{project_id}/time/{entry_id}", response_model=EntryOut)
async def edit_time(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    body: EntryPatch,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    e = await _entry(db, user, project_id, entry_id)
    before = {"day": e.day.isoformat(), "minutes": e.minutes}
    changes = body.model_dump(exclude_unset=True)
    if changes.get("day") and changes["day"] != e.day and e.node_id is not None:
        taken = (
            await db.execute(
                select(TimeEntry.id).where(
                    TimeEntry.node_id == e.node_id, TimeEntry.user_id == e.user_id, TimeEntry.day == changes["day"]
                )
            )
        ).first()
        if taken:
            raise HTTPException(409, "Il y a déjà du temps saisi ce jour-là sur cette tâche : modifiez cette ligne")
    if changes.get("day"):
        e.day = changes["day"]
    if changes.get("minutes"):
        e.minutes = changes["minutes"]
    if "note" in changes:
        e.note = (changes["note"] or "").strip() or None
    await _record(db, user, request, "edit_time", e, before)
    await db.commit()
    return (await _out(db, user, [e]))[0]


@router.delete("/projects/{project_id}/time/{entry_id}", status_code=204)
async def drop_time(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    e = await _entry(db, user, project_id, entry_id)
    await _record(db, user, request, "delete_time", e)
    await db.delete(e)
    await db.commit()


async def _summary(db: AsyncSession, project_id: uuid.UUID, entries: list[TimeEntry]) -> list[dict]:
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == project_id))).scalars())
    sched = await project_schedule(db, project_id)
    plan = await ts.planned(db, sched)
    spent = ts.spent(entries, nodes)
    return [
        {"title": i["title"], "level": i["level"], "planned": plan.get(i["id"], 0), "spent": spent.get(i["id"], 0)}
        for i in sched["items"]
    ]


def _file(content: bytes, fmt: str, base: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", base)[:60]
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    return Response(
        content,
        media_type=MEDIA[fmt],
        headers={"Content-Disposition": f'attachment; filename="{safe}-{stamp}.{fmt}"', "Cache-Control": "no-store"},
    )


@router.get("/projects/{project_id}/time.{fmt}")
async def export_project_time(
    project_id: uuid.UUID,
    fmt: Fmt,
    request: Request,
    lang: Lang = "fr",
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Temps passé de l'intervention : toutes les saisies, et le prévu / réel par tâche (Excel)."""
    project = await db.get(Project, project_id)
    entries = list(
        (
            await db.execute(
                select(TimeEntry)
                .where(TimeEntry.project_id == project_id)
                .order_by(TimeEntry.day, TimeEntry.created_at)
            )
        ).scalars()
    )
    names = await _names(db, {e.user_id for e in entries})
    rows = [
        {
            "day": e.day,
            "person": names.get(e.user_id, "?"),
            "project": f"{project.code} · {project.title}",
            "task": e.node_title,
            "minutes": e.minutes,
            "note": e.note,
        }
        for e in entries
    ]
    if fmt == "csv":
        content = ts.to_csv(rows, lang)
    else:
        content = ts.to_xlsx(rows, await _summary(db, project_id, entries), lang, project.title)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=f"export_time_{fmt}",
        object_type="project",
        object_id=project_id,
        after={"rows": len(rows)},
    )
    await db.commit()
    return _file(content, fmt, f"{'temps' if lang == 'fr' else 'time'}-{project.code}")


# --- Feuille de temps d'une personne ----------------------------------------------------


async def _sheet_scope(db: AsyncSession, viewer: User, person_id: uuid.UUID) -> tuple[User, set | None]:
    """Personne et interventions dont on peut voir le temps (None : toutes)."""
    person = await db.get(User, person_id)
    access = await teams.person_access(db, viewer, person_id) if person and person.deleted_at is None else None
    if access is None:
        raise HTTPException(404, "Personne introuvable")
    if access == "full":
        return person, None
    mine = set(await teams.project_roles(db, viewer.id))
    return person, mine


async def _sheet(db: AsyncSession, viewer: User, person_id: uuid.UUID, start: date, end: date) -> Sheet:
    person, allowed = await _sheet_scope(db, viewer, person_id)
    q = select(TimeEntry).where(TimeEntry.user_id == person_id, TimeEntry.day >= start, TimeEntry.day <= end)
    entries = list((await db.execute(q.order_by(TimeEntry.day))).scalars())
    # Tâches en cours ou à faire où la personne est affectée : des lignes prêtes à remplir.
    assigned = (
        (
            await db.execute(
                select(PlanNode)
                .join(NodeAssignee, NodeAssignee.node_id == PlanNode.id)
                .join(Project, Project.id == PlanNode.project_id)
                .where(
                    NodeAssignee.user_id == person_id,
                    PlanNode.status != NodeStatus.termine,
                    PlanNode.kind != NodeKind.jalon,
                    Project.deleted_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    pids = {e.project_id for e in entries} | {n.project_id for n in assigned}
    projects = {
        p.id: p
        for p in (await db.execute(select(Project).where(Project.id.in_(pids)))).scalars()
        if p.deleted_at is None
    }
    if allowed is not None:
        projects = {k: v for k, v in projects.items() if k in allowed}
    viewer_roles = await teams.project_roles(db, viewer.id)
    bypass = teams.admin_bypass(viewer)
    node_ids = {e.node_id for e in entries if e.node_id} | {n.id for n in assigned}
    nodes = {n.id: n for n in (await db.execute(select(PlanNode).where(PlanNode.id.in_(node_ids)))).scalars()}
    # Une tâche maître n'est pas une ligne à remplir : on saisit sur ses sous-tâches.
    has_kids = set((await db.execute(select(PlanNode.parent_id).where(PlanNode.parent_id.in_(node_ids)))).scalars())
    rows: dict = {}
    log_cache: dict = {}

    async def row_for(pid, nid, title):
        key = (pid, nid, title if nid is None else None)
        if key not in rows:
            if pid not in log_cache:
                log_cache[pid] = await ts.can_log(db, viewer, pid, person_id)
            n = nodes.get(nid) if nid else None
            rows[key] = SheetRow(
                project_id=pid,
                project_code=projects[pid].code,
                project_title=projects[pid].title,
                node_id=nid,
                node_title=n.title if n else title,
                status=n.status if n else None,
                can_log=log_cache[pid] and nid is not None,
                can_open=bypass or pid in viewer_roles,
                cells={},
            )
        return rows[key]

    for n in assigned:
        if n.project_id in projects and n.id not in has_kids:
            await row_for(n.project_id, n.id, n.title)
    total = 0
    for e in entries:
        if e.project_id not in projects:
            continue
        r = await row_for(e.project_id, e.node_id, e.node_title)
        r.cells[e.day.isoformat()] = SheetCell(id=e.id, minutes=e.minutes, note=e.note)
        total += e.minutes
    ordered = sorted(rows.values(), key=lambda r: (r.project_code, r.node_title.lower()))
    return Sheet(
        person_id=person_id, display_name=person.display_name, start=start, end=end, rows=ordered, total_min=total
    )


@router.get("/people/{person_id}/timesheet", response_model=Sheet)
async def person_sheet(
    person_id: uuid.UUID,
    start: date | None = None,
    end: date | None = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Feuille de temps d'une personne (par défaut la semaine en cours). Même accès que sa fiche."""
    start, end = _span(start, end)
    return await _sheet(db, user, person_id, start, end)


@router.put("/people/{person_id}/timesheet", response_model=Sheet)
async def set_cell(
    person_id: uuid.UUID,
    body: CellIn,
    request: Request,
    start: date | None = None,
    end: date | None = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fixe le temps d'une case de la feuille (personne, tâche, jour). 0 efface la case."""
    node = await db.get(PlanNode, body.node_id)
    if node is None:
        raise HTTPException(404, "Tâche introuvable")
    project = await db.get(Project, node.project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(404, "Tâche introuvable")
    await _sheet_scope(db, user, person_id)
    await _check(db, user, node.project_id, person_id)
    if node.kind == NodeKind.jalon:
        raise HTTPException(422, "Un jalon ne reçoit pas de temps passé")
    e = (
        await db.execute(
            select(TimeEntry).where(
                TimeEntry.node_id == node.id, TimeEntry.user_id == person_id, TimeEntry.day == body.day
            )
        )
    ).scalar_one_or_none()
    if body.minutes == 0:
        if e is not None:
            await _record(db, user, request, "delete_time", e)
            await db.delete(e)
    elif e is None:
        e = await _add(db, node, person_id, body.day, body.minutes, body.note, user.id)
        await _record(db, user, request, "log_time", e)
    else:
        before = {"day": e.day.isoformat(), "minutes": e.minutes}
        e.minutes = body.minutes
        if body.note is not None:
            e.note = body.note.strip() or None
        await _record(db, user, request, "edit_time", e, before)
    await db.commit()
    start, end = _span(start, end)
    return await _sheet(db, user, person_id, start, end)


@router.get("/people/{person_id}/timesheet.{fmt}")
async def export_sheet(
    person_id: uuid.UUID,
    fmt: Fmt,
    request: Request,
    start: date | None = None,
    end: date | None = None,
    lang: Lang = "fr",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    start, end = _span(start, end)
    sheet = await _sheet(db, user, person_id, start, end)
    rows = []
    for r in sheet.rows:
        for day, c in sorted(r.cells.items()):
            rows.append(
                {
                    "day": day,
                    "person": sheet.display_name,
                    "project": f"{r.project_code} · {r.project_title}",
                    "task": r.node_title,
                    "minutes": c.minutes,
                    "note": c.note,
                }
            )
    rows.sort(key=lambda x: (x["day"], x["project"], x["task"]))
    content = ts.to_csv(rows, lang) if fmt == "csv" else ts.to_xlsx(rows, None, lang, sheet.display_name)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=f"export_timesheet_{fmt}",
        object_type="person",
        object_id=person_id,
        after={"rows": len(rows), "start": start.isoformat(), "end": end.isoformat()},
    )
    await db.commit()
    label = "feuille-de-temps" if lang == "fr" else "timesheet"
    return _file(content, fmt, f"{label}-{sheet.display_name}-{start.isoformat()}")
