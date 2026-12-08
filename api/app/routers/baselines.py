"""Plannings de référence : figer la chronologie à un moment et mesurer les glissements.

On fige le planning « prévu » (celui de la Chronologie, sans recalage sur maintenant). Une
intervention peut garder plusieurs références (planning validé au lancement, replanification
après le comité…) ; la référence principale est celle que la Chronologie compare par défaut.

La comparaison rapproche les lignes par identifiant de tâche :
- « décalée » : début ou fin différents ;
- « nouvelle » : ajoutée à la carte après la référence ;
- « retirée » : présente dans la référence, plus sur la carte.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import client_ip, require
from ..models import Baseline, User
from ..schedule import aware
from ..security import Action
from .schedule import project_schedule

router = APIRouter(prefix="/projects", tags=["planning"])

MAX_BASELINES = 20


class BaselineIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=2000)
    is_primary: bool = True


class BaselinePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=2000)
    is_primary: bool | None = None


class BaselineOut(BaseModel):
    id: uuid.UUID
    name: str
    note: str | None
    is_primary: bool
    start_at: datetime | None
    end_at: datetime | None
    window_start: datetime | None
    window_end: datetime | None
    tasks: int
    created_at: datetime
    created_by: str | None


class Slip(BaseModel):
    id: uuid.UUID
    title: str
    parent_id: uuid.UUID | None
    level: int
    kind: str
    # moved, same, new, removed
    state: str
    base_start: datetime | None
    base_end: datetime | None
    start: datetime | None
    end: datetime | None
    start_delta_min: int | None
    end_delta_min: int | None
    duration_delta_min: int | None


class Comparison(BaseModel):
    baseline: BaselineOut
    end_delta_min: int | None
    moved: int
    later: int
    earlier: int
    new: int
    removed: int
    items: list[Slip]


def _iso(v) -> str | None:
    return aware(v).isoformat() if v else None


def _minutes(a, b) -> int:
    return round((aware(a) - aware(b)).total_seconds() / 60)


async def _out(db: AsyncSession, b: Baseline) -> BaselineOut:
    who = await db.get(User, b.created_by) if b.created_by else None
    return BaselineOut(
        id=b.id,
        name=b.name,
        note=b.note,
        is_primary=b.is_primary,
        start_at=aware(b.start_at),
        end_at=aware(b.end_at),
        window_start=aware(b.window_start),
        window_end=aware(b.window_end),
        tasks=len(b.items or []),
        created_at=aware(b.created_at),
        created_by=who.display_name if who else None,
    )


async def _get(db: AsyncSession, project_id: uuid.UUID, baseline_id: uuid.UUID) -> Baseline:
    b = await db.get(Baseline, baseline_id)
    if b is None or b.project_id != project_id:
        raise HTTPException(404, "Référence introuvable")
    return b


async def _only_primary(db: AsyncSession, project_id: uuid.UUID, keep: uuid.UUID) -> None:
    await db.execute(
        update(Baseline).where(Baseline.project_id == project_id, Baseline.id != keep).values(is_primary=False)
    )


@router.get("/{project_id}/baselines", response_model=list[BaselineOut])
async def list_baselines(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    rows = (
        await db.execute(select(Baseline).where(Baseline.project_id == project_id).order_by(Baseline.created_at.desc()))
    ).scalars()
    return [await _out(db, b) for b in rows]


@router.post("/{project_id}/baselines", response_model=BaselineOut, status_code=201)
async def freeze(
    project_id: uuid.UUID,
    body: BaselineIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Fige le planning tel qu'il est maintenant."""
    count = (await db.execute(select(func.count()).where(Baseline.project_id == project_id))).scalar_one()
    if count >= MAX_BASELINES:
        raise HTTPException(409, "20 références au plus par intervention : supprimez-en une ancienne")
    s = await project_schedule(db, project_id)
    if not s["items"]:
        raise HTTPException(422, "La carte est vide : rien à figer")
    items = [
        {
            "id": str(i["id"]),
            "parent_id": str(i["parent_id"]) if i["parent_id"] else None,
            "title": i["title"],
            "kind": i["kind"],
            "level": i["level"],
            "start": _iso(i["start"]),
            "end": _iso(i["end"]),
            "duration_min": i["duration_min"],
        }
        for i in s["items"]
    ]
    b = Baseline(
        project_id=project_id,
        name=" ".join(body.name.split()),
        note=(body.note or "").strip() or None,
        is_primary=body.is_primary or count == 0,
        start_at=s["start"],
        end_at=s["work_end"],
        window_start=s["window_start"],
        window_end=s["window_end"],
        items=items,
        created_by=user.id,
    )
    db.add(b)
    await db.flush()
    if b.is_primary:
        await _only_primary(db, project_id, b.id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="freeze_baseline",
        object_type="project",
        object_id=project_id,
        after={"baseline": str(b.id), "name": b.name, "tasks": len(items), "end": _iso(b.end_at)},
    )
    await db.commit()
    return await _out(db, b)


@router.patch("/{project_id}/baselines/{baseline_id}", response_model=BaselineOut)
async def edit_baseline(
    project_id: uuid.UUID,
    baseline_id: uuid.UUID,
    body: BaselinePatch,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Renommer, annoter ou désigner comme référence principale. Le planning figé, lui, ne change pas."""
    b = await _get(db, project_id, baseline_id)
    before = {"name": b.name, "is_primary": b.is_primary}
    if body.name is not None:
        b.name = " ".join(body.name.split())
    if "note" in body.model_fields_set:
        b.note = (body.note or "").strip() or None
    if body.is_primary is not None:
        b.is_primary = body.is_primary
        if body.is_primary:
            await _only_primary(db, project_id, b.id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="edit_baseline",
        object_type="project",
        object_id=project_id,
        before=before,
        after={"name": b.name, "is_primary": b.is_primary},
    )
    await db.commit()
    return await _out(db, b)


@router.delete("/{project_id}/baselines/{baseline_id}", status_code=204)
async def drop_baseline(
    project_id: uuid.UUID,
    baseline_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    b = await _get(db, project_id, baseline_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete_baseline",
        object_type="project",
        object_id=project_id,
        before={"baseline": str(b.id), "name": b.name},
    )
    await db.delete(b)
    await db.commit()


def compare(base: list[dict], current: list[dict]) -> list[dict]:
    """Rapproche la référence et le planning actuel, ligne par ligne (testé seul)."""
    now = {str(i["id"]): i for i in current}
    old = {i["id"]: i for i in base}
    out = []
    for i in current:
        key = str(i["id"])
        b = old.get(key)
        if b is None:
            out.append({**_line(i, None), "state": "new"})
            continue
        line = _line(i, b)
        line["state"] = "moved" if line["start_delta_min"] or line["end_delta_min"] else "same"
        out.append(line)
    for b in base:
        if b["id"] not in now:
            out.append(
                {
                    "id": b["id"],
                    "title": b["title"],
                    "parent_id": b["parent_id"],
                    "level": b["level"],
                    "kind": b["kind"],
                    "state": "removed",
                    "base_start": b["start"],
                    "base_end": b["end"],
                    "start": None,
                    "end": None,
                    "start_delta_min": None,
                    "end_delta_min": None,
                    "duration_delta_min": None,
                }
            )
    return out


def _line(i: dict, b: dict | None) -> dict:
    out = {
        "id": i["id"],
        "title": i["title"],
        "parent_id": i["parent_id"],
        "level": i["level"],
        "kind": i["kind"],
        "base_start": None,
        "base_end": None,
        "start": i["start"],
        "end": i["end"],
        "start_delta_min": None,
        "end_delta_min": None,
        "duration_delta_min": None,
    }
    if b is not None:
        bs, be = datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])
        out.update(
            base_start=bs,
            base_end=be,
            start_delta_min=_minutes(i["start"], bs),
            end_delta_min=_minutes(i["end"], be),
            duration_delta_min=i["duration_min"] - (b.get("duration_min") or 0),
        )
    return out


@router.get("/{project_id}/baselines/{baseline_id}/compare", response_model=Comparison)
async def compare_baseline(
    project_id: uuid.UUID,
    baseline_id: uuid.UUID,
    _: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Glissements du planning actuel par rapport à la référence."""
    b = await _get(db, project_id, baseline_id)
    s = await project_schedule(db, project_id)
    lines = compare(b.items or [], s["items"])
    parents = {str(i["parent_id"]) for i in lines if i["parent_id"]}
    leaves = [x for x in lines if str(x["id"]) not in parents]
    moved = [x for x in leaves if x["state"] == "moved"]
    return Comparison(
        baseline=await _out(db, b),
        end_delta_min=_minutes(s["work_end"], b.end_at) if b.end_at else None,
        moved=len(moved),
        later=sum(1 for x in moved if (x["end_delta_min"] or 0) > 0),
        earlier=sum(1 for x in moved if (x["end_delta_min"] or 0) < 0),
        new=sum(1 for x in leaves if x["state"] == "new"),
        removed=sum(1 for x in leaves if x["state"] == "removed"),
        items=[Slip(**x) for x in lines],
    )
