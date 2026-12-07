"""Registres de pilotage d'une intervention.

Cinq registres partagent la table project_entry (voir le modèle ProjectEntry pour le sens
des champs selon le type) :
- risques, notés en probabilité × impact ;
- parties prenantes, placées sur la grille pouvoir / intérêt ;
- SWOT de l'intervention ;
- changements, suivis le long du circuit ITIL (demande, évaluation, CAB…) ;
- applications et leurs dépendances, pour la carte applicative.

Lecture avec le droit de voir l'intervention, écriture avec celui de modifier sa structure,
comme pour la carte. Chaque modification passe au journal.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..db import get_db
from ..deps import client_ip, require
from ..models import ProjectEntry, User
from ..security import Action

router = APIRouter(prefix="/projects", tags=["registres"])

Kind = Literal["risque", "partie_prenante", "swot", "changement", "application"]

# Valeurs permises pour category et state, par registre. None = champ sans objet.
CATEGORIES: dict[str, tuple[str, ...] | None] = {
    "risque": ("menace", "opportunite"),
    "partie_prenante": ("favorable", "neutre", "reserve", "opposant"),
    "swot": ("forces", "faiblesses", "opportunites", "menaces"),
    "changement": ("standard", "normal", "urgent"),
    "application": ("application", "base", "service", "infra", "externe"),
}
STATES: dict[str, tuple[str, ...] | None] = {
    "risque": ("ouvert", "surveille", "traite", "clos"),
    "partie_prenante": None,
    "swot": None,
    "changement": ("soumis", "evalue", "approuve", "planifie", "realise", "revu", "clos", "refuse"),
    "application": None,
}
# Valeurs par défaut à la création.
DEFAULTS: dict[str, dict] = {
    "risque": {"category": "menace", "state": "ouvert", "score_a": 3, "score_b": 3},
    "partie_prenante": {"category": "neutre", "score_a": 3, "score_b": 3},
    "swot": {"category": "forces"},
    "changement": {"category": "normal", "state": "soumis"},
    "application": {"category": "application"},
}
MAX_ENTRIES = 500

Score = Field(default=None, ge=1, le=5)


class EntryIn(BaseModel):
    kind: Kind
    title: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    owner: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=24)
    state: str | None = Field(default=None, max_length=24)
    score_a: int | None = Score
    score_b: int | None = Score
    due_at: datetime | None = None
    links: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class EntryPatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    owner: str | None = Field(default=None, max_length=120)
    category: str | None = Field(default=None, max_length=24)
    state: str | None = Field(default=None, max_length=24)
    score_a: int | None = Score
    score_b: int | None = Score
    due_at: datetime | None = None
    links: list[uuid.UUID] | None = Field(default=None, max_length=100)
    position: int | None = Field(default=None, ge=0, le=100000)


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    position: int
    title: str
    notes: str | None
    owner: str | None
    category: str | None
    state: str | None
    score_a: int | None
    score_b: int | None
    due_at: datetime | None
    links: list[uuid.UUID]
    version: int


def _out(e: ProjectEntry) -> EntryOut:
    return EntryOut(
        id=e.id,
        kind=e.kind,
        position=e.position,
        title=e.title,
        notes=e.notes,
        owner=e.owner,
        category=e.category,
        state=e.state,
        score_a=e.score_a,
        score_b=e.score_b,
        due_at=e.due_at,
        links=[uuid.UUID(str(x)) for x in (e.links or [])],
        version=e.version,
    )


def check_values(kind: str, category: str | None, state: str | None) -> None:
    """Refuse une catégorie ou une étape qui n'existe pas pour ce registre."""
    allowed = CATEGORIES[kind]
    if category is not None and (allowed is None or category not in allowed):
        raise HTTPException(422, "Catégorie inconnue pour ce registre")
    allowed = STATES[kind]
    if state is not None and (allowed is None or state not in allowed):
        raise HTTPException(422, "Étape inconnue pour ce registre")


async def _clean_links(
    db: AsyncSession, project_id: uuid.UUID, kind: str, me: uuid.UUID | None, links: list[uuid.UUID]
) -> list[str]:
    """Seules les applications dépendent d'autres applications de la même intervention."""
    if not links:
        return []
    if kind != "application":
        raise HTTPException(422, "Seule une application dépend d'autres applications")
    wanted = list(dict.fromkeys(links))
    if me in wanted:
        raise HTTPException(422, "Une application ne peut pas dépendre d'elle-même")
    q = select(ProjectEntry.id).where(
        ProjectEntry.project_id == project_id, ProjectEntry.kind == "application", ProjectEntry.id.in_(wanted)
    )
    found = set((await db.execute(q)).scalars())
    if len(found) != len(wanted):
        raise HTTPException(422, "Dépendance vers une application inconnue")
    return [str(x) for x in wanted]


def _snapshot(e: ProjectEntry) -> dict:
    return {k: v for k, v in _out(e).model_dump(mode="json").items() if k not in {"id", "version"}}


@router.get("/{project_id}/entries", response_model=list[EntryOut])
async def list_entries(
    project_id: uuid.UUID,
    kind: Kind | None = Query(default=None),
    _: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    q = select(ProjectEntry).where(ProjectEntry.project_id == project_id)
    if kind:
        q = q.where(ProjectEntry.kind == kind)
    rows = (await db.execute(q.order_by(ProjectEntry.kind, ProjectEntry.position, ProjectEntry.created_at))).scalars()
    return [_out(e) for e in rows]


@router.post("/{project_id}/entries", response_model=EntryOut, status_code=201)
async def create_entry(
    project_id: uuid.UUID,
    body: EntryIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    count = await db.scalar(select(func.count()).select_from(ProjectEntry).where(ProjectEntry.project_id == project_id))
    if (count or 0) >= MAX_ENTRIES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Trop de lignes dans les registres de cette intervention")
    values = {**DEFAULTS[body.kind], **body.model_dump(exclude_unset=True, exclude={"kind", "links"})}
    check_values(body.kind, values.get("category"), values.get("state"))
    last = await db.scalar(
        select(func.max(ProjectEntry.position)).where(
            ProjectEntry.project_id == project_id, ProjectEntry.kind == body.kind
        )
    )
    entry = ProjectEntry(
        id=uuid.uuid4(),
        project_id=project_id,
        kind=body.kind,
        position=(last + 1) if last is not None else 0,
        **values,
    )
    entry.links = await _clean_links(db, project_id, body.kind, entry.id, body.links)
    db.add(entry)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="entry",
        object_id=entry.id,
        after=_snapshot(entry),
    )
    await db.commit()
    return _out(entry)


async def _get(db: AsyncSession, project_id: uuid.UUID, entry_id: uuid.UUID) -> ProjectEntry:
    entry = await db.get(ProjectEntry, entry_id)
    if entry is None or entry.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ligne introuvable")
    return entry


@router.patch("/{project_id}/entries/{entry_id}", response_model=EntryOut)
async def update_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    body: EntryPatch,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    entry = await _get(db, project_id, entry_id)
    if entry.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "La ligne a été modifiée entre-temps, rechargez-la")
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if "title" in changes and changes["title"] is None:
        del changes["title"]
    check_values(entry.kind, changes.get("category"), changes.get("state"))
    before = _snapshot(entry)
    if "links" in changes:
        changes["links"] = await _clean_links(db, project_id, entry.kind, entry.id, changes["links"] or [])
    for k, v in changes.items():
        setattr(entry, k, v)
    entry.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="entry",
        object_id=entry.id,
        before=before,
        after=_snapshot(entry),
    )
    await db.commit()
    return _out(entry)


@router.delete("/{project_id}/entries/{entry_id}", status_code=204)
async def delete_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    entry = await _get(db, project_id, entry_id)
    before = _snapshot(entry)
    # Les applications qui dépendaient de celle-ci perdent ce lien.
    if entry.kind == "application":
        q = select(ProjectEntry).where(ProjectEntry.project_id == project_id, ProjectEntry.kind == "application")
        for other in (await db.execute(q)).scalars():
            if other.links and str(entry.id) in other.links:
                other.links = [x for x in other.links if x != str(entry.id)]
                other.version += 1
    await db.delete(entry)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="entry",
        object_id=entry_id,
        before=before,
    )
    await db.commit()
