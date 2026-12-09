"""Disponibilités : congés, absences, formations, astreintes et rythme de travail (temps partiel).

Les règles de visibilité et de modification sont dans app/availability.py.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from .. import availability as av
from ..db import get_db
from ..deps import client_ip, current_user, require
from ..models import Availability, AvailabilityKind, NodeAssignee, PlanNode, User, WorkPattern
from ..schedule import aware
from ..security import Action
from .schedule import project_schedule

router = APIRouter(tags=["disponibilites"])

# Une absence saisie sur plus d'un an est sans doute une erreur de date.
MAX_DAYS = 400


class PatternIn(BaseModel):
    hours_per_day: float | None = Field(default=None, gt=0, le=24)
    work_days: list[int] | None = None
    note: str | None = Field(default=None, max_length=200)

    @field_validator("work_days")
    @classmethod
    def _days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("Jours de 1 (lundi) à 7 (dimanche)")
        return sorted(set(v))


class PatternOut(PatternIn):
    pass


class PersonOut(BaseModel):
    id: uuid.UUID
    display_name: str
    has_login: bool
    can_edit: bool
    pattern: PatternOut | None = None


class PeriodIn(BaseModel):
    user_id: uuid.UUID
    kind: AvailabilityKind
    start_at: datetime
    end_at: datetime
    label: str | None = Field(default=None, max_length=160)

    @model_validator(mode="after")
    def _dates(self):
        if aware(self.end_at) <= aware(self.start_at):
            raise ValueError("La fin doit être après le début")
        if (aware(self.end_at) - aware(self.start_at)).days > MAX_DAYS:
            raise ValueError("Une période ne dépasse pas 400 jours")
        return self


class PeriodPatch(BaseModel):
    kind: AvailabilityKind | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    label: str | None = Field(default=None, max_length=160)


class PeriodOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    kind: AvailabilityKind
    start_at: datetime
    end_at: datetime
    # Motif : seulement pour ceux qui peuvent modifier la période
    label: str | None = None
    can_edit: bool


class Conflict(BaseModel):
    node_id: uuid.UUID
    title: str
    user_id: uuid.UUID
    availability_id: uuid.UUID
    kind: AvailabilityKind
    start_at: datetime
    end_at: datetime
    task_start: datetime
    task_end: datetime


class Overview(BaseModel):
    people: list[PersonOut]
    periods: list[PeriodOut]


class ProjectOverview(Overview):
    conflicts: list[Conflict]


def _pattern(w: WorkPattern | None) -> PatternOut | None:
    if w is None:
        return None
    return PatternOut(hours_per_day=w.hours_per_day, work_days=w.work_days, note=w.note)


def _period(a: Availability, editable: set) -> PeriodOut:
    can = a.user_id in editable
    return PeriodOut(
        id=a.id,
        user_id=a.user_id,
        kind=a.kind,
        start_at=aware(a.start_at),
        end_at=aware(a.end_at),
        label=a.label if can else None,
        can_edit=can,
    )


async def _overview(db: AsyncSession, viewer: User, ids: set, start, end) -> tuple[list[PersonOut], list[PeriodOut]]:
    people = (
        (await db.execute(select(User).where(User.id.in_(ids), User.deleted_at.is_(None)).order_by(User.display_name)))
        .scalars()
        .all()
    )
    editable = {p.id for p in people if await av.can_edit(db, viewer, p)}
    pats = await av.patterns(db, {p.id for p in people})
    out = [
        PersonOut(
            id=p.id,
            display_name=p.display_name,
            has_login=p.has_login,
            can_edit=p.id in editable,
            pattern=_pattern(pats.get(p.id)),
        )
        for p in people
    ]
    periods = await av.periods(db, {p.id for p in people}, start, end)
    return out, [_period(a, editable) for a in periods]


async def _person(db: AsyncSession, viewer: User, person_id: uuid.UUID) -> User:
    person = await db.get(User, person_id)
    if person is None or person.deleted_at is not None or person_id not in await av.visible_people(db, viewer):
        raise HTTPException(404, "Personne introuvable")
    if not await av.can_edit(db, viewer, person):
        raise HTTPException(403, "Vous ne pouvez pas modifier les disponibilités de cette personne")
    return person


@router.get("/availability", response_model=Overview)
async def overview(
    start: datetime | None = None,
    end: datetime | None = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Disponibilités des personnes avec qui l'on travaille, sur la période demandée."""
    people, periods = await _overview(db, user, await av.visible_people(db, user), start, end)
    return Overview(people=people, periods=periods)


@router.post("/availability", response_model=PeriodOut, status_code=201)
async def add_period(
    body: PeriodIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    await _person(db, user, body.user_id)
    a = Availability(
        user_id=body.user_id,
        kind=body.kind,
        start_at=body.start_at,
        end_at=body.end_at,
        label=(body.label or "").strip() or None,
        created_by=user.id,
    )
    db.add(a)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="add_availability",
        object_type="person",
        object_id=body.user_id,
        after={"kind": body.kind.value, "start_at": body.start_at.isoformat(), "end_at": body.end_at.isoformat()},
    )
    await db.commit()
    return _period(a, {a.user_id})


@router.patch("/availability/{period_id}", response_model=PeriodOut)
async def edit_period(
    period_id: uuid.UUID,
    body: PeriodPatch,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    a = await db.get(Availability, period_id)
    if a is None:
        raise HTTPException(404, "Période introuvable")
    await _person(db, user, a.user_id)
    before = {"kind": a.kind.value, "start_at": aware(a.start_at).isoformat(), "end_at": aware(a.end_at).isoformat()}
    changes = body.model_dump(exclude_unset=True)
    if "kind" in changes and changes["kind"] is None:
        changes.pop("kind")
    for k in ("start_at", "end_at"):
        if k in changes and changes[k] is None:
            changes.pop(k)
    start = changes.get("start_at", a.start_at)
    end = changes.get("end_at", a.end_at)
    if aware(end) <= aware(start):
        raise HTTPException(422, "La fin doit être après le début")
    if (aware(end) - aware(start)).days > MAX_DAYS:
        raise HTTPException(422, "Une période ne dépasse pas 400 jours")
    for k, v in changes.items():
        setattr(a, k, ((v or "").strip() or None) if k == "label" else v)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="edit_availability",
        object_type="person",
        object_id=a.user_id,
        before=before,
        after={"kind": a.kind.value, "start_at": aware(a.start_at).isoformat(), "end_at": aware(a.end_at).isoformat()},
    )
    await db.commit()
    return _period(a, {a.user_id})


@router.delete("/availability/{period_id}", status_code=204)
async def drop_period(
    period_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    a = await db.get(Availability, period_id)
    if a is None:
        raise HTTPException(404, "Période introuvable")
    await _person(db, user, a.user_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete_availability",
        object_type="person",
        object_id=a.user_id,
        before={"kind": a.kind.value, "start_at": aware(a.start_at).isoformat(), "end_at": aware(a.end_at).isoformat()},
    )
    await db.delete(a)
    await db.commit()


@router.put("/people/{person_id}/work-pattern", response_model=PatternOut | None)
async def set_pattern(
    person_id: uuid.UUID,
    body: PatternIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rythme de travail. Tout vide : on revient aux réglages de la vue Charge."""
    await _person(db, user, person_id)
    w = await db.get(WorkPattern, person_id)
    empty = body.hours_per_day is None and not body.work_days and not (body.note or "").strip()
    if empty:
        if w is not None:
            await db.delete(w)
    else:
        if w is None:
            w = WorkPattern(user_id=person_id)
            db.add(w)
        w.hours_per_day = body.hours_per_day
        w.work_days = body.work_days or None
        w.note = (body.note or "").strip() or None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="set_work_pattern",
        object_type="person",
        object_id=person_id,
        after=body.model_dump(),
    )
    await db.commit()
    return None if empty else _pattern(w)


@router.get("/projects/{project_id}/availability", response_model=ProjectOverview)
async def project_overview(
    project_id: uuid.UUID,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Disponibilités des personnes de l'intervention et affectations qui tombent pendant une absence."""
    ids = await av.project_people(db, {project_id})
    sched = await project_schedule(db, project_id)
    people, periods = await _overview(db, user, ids, None, None)
    rows = (
        await db.execute(
            select(NodeAssignee.node_id, NodeAssignee.user_id)
            .join(PlanNode, PlanNode.id == NodeAssignee.node_id)
            .where(PlanNode.project_id == project_id)
        )
    ).all()
    assignees: dict = {}
    for nid, uid in rows:
        assignees.setdefault(nid, []).append(uid)
    absences = await av.periods(db, ids)
    found = av.conflicts(sched["items"], assignees, absences)
    return ProjectOverview(people=people, periods=periods, conflicts=[Conflict(**c) for c in found])
