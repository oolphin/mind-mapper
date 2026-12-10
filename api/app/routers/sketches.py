"""Dessin sur la carte.

- Annotations : dessin gardé tel quel, bulles de texte. Lecture avec le droit de voir
  l'intervention, écriture avec celui de modifier sa structure, comme pour la carte.
- Application d'un dessin reconnu : tâches, check-lists, tableaux, rattachements, dépendances
  et annotations créés d'un coup, dans une seule transaction (un seul Ctrl+Z côté navigateur).
- Écriture apprise : les caractères tracés par l'utilisateur dans « Apprendre mon écriture ».
- Aide extérieure facultative (voir ink_engine.py) : lecture d'une image d'écriture ou de tout
  le dessin, par le moteur de l'installation (réglé par l'administrateur) ou par le service
  personnel de l'utilisateur, chacun avec un essai depuis l'interface.

La reconnaissance elle-même se fait dans le navigateur : le serveur ne reçoit que le résultat
relu et validé dans l'aperçu.
"""

import math
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, ink_engine, secretbox
from ..db import get_db
from ..deps import client_ip, current_user, require, require_admin, sudo
from ..models import ChecklistItem, MapAnnotation, NodeDependency, NodeKind, PlanNode, User
from ..security import Action

router = APIRouter(prefix="/projects", tags=["dessin"])
me = APIRouter(prefix="/me", tags=["dessin"])
admin = APIRouter(prefix="/admin/ink-engine", tags=["admin"], dependencies=[Depends(sudo)])

MAX_ANNOTATIONS = 300
MAX_POINTS = 60_000
MAX_STROKES = 2_000
COORD = 1_000_000.0
HEX = r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$"

Coord = Annotated[float, Field(ge=-COORD, le=COORD)]
Size = Annotated[float, Field(ge=0, le=COORD)]


class InkStroke(BaseModel):
    # Points à plat : x0, y0, x1, y1… relatifs au coin de l'annotation.
    p: list[float] = Field(min_length=2, max_length=MAX_POINTS)
    c: str | None = Field(default=None, pattern=HEX)
    w: float | None = Field(default=None, ge=0.5, le=40)

    @field_validator("p")
    @classmethod
    def _pairs(cls, v: list[float]) -> list[float]:
        if len(v) % 2 or any(not math.isfinite(x) or abs(x) > COORD for x in v):
            raise ValueError("points attendus par paires")
        return [round(x, 1) for x in v]


class AnnotationIn(BaseModel):
    # Fourni seulement pour remettre une annotation à l'identique (annuler une suppression).
    id: uuid.UUID | None = None
    kind: Literal["ink", "note"]
    x: Coord
    y: Coord
    w: Size
    h: Size
    strokes: list[InkStroke] | None = Field(default=None, max_length=MAX_STROKES)
    text: str | None = Field(default=None, max_length=2000)
    shape: Literal["bubble", "rect"] | None = None
    color: str | None = Field(default=None, pattern=HEX)


class AnnotationPatch(BaseModel):
    version: int
    x: Coord | None = None
    y: Coord | None = None
    w: Size | None = None
    h: Size | None = None
    text: str | None = Field(default=None, max_length=2000)


class AnnotationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    x: float
    y: float
    w: float
    h: float
    data: dict
    color: str | None
    version: int


def _data(body: AnnotationIn) -> dict:
    if body.kind == "ink":
        if not body.strokes:
            raise HTTPException(422, "Un dessin doit avoir au moins un trait")
        if sum(len(s.p) for s in body.strokes) > MAX_POINTS:
            raise HTTPException(422, "Dessin trop détaillé")
        return {"strokes": [s.model_dump(exclude_none=True) for s in body.strokes]}
    text = (body.text or "").strip()
    if not text:
        raise HTTPException(422, "Une bulle doit avoir un texte")
    return {"text": text, "shape": body.shape or "bubble"}


async def _count(db: AsyncSession, project_id: uuid.UUID) -> int:
    q = select(func.count()).select_from(MapAnnotation).where(MapAnnotation.project_id == project_id)
    return (await db.execute(q)).scalar_one()


async def _annotation(db: AsyncSession, project_id: uuid.UUID, body: AnnotationIn, user: User) -> MapAnnotation:
    if body.id and await db.get(MapAnnotation, body.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette annotation existe déjà")
    a = MapAnnotation(
        project_id=project_id,
        kind=body.kind,
        x=body.x,
        y=body.y,
        w=body.w,
        h=body.h,
        data=_data(body),
        color=body.color,
        created_by=user.id,
    )
    if body.id:
        a.id = body.id
    db.add(a)
    return a


@router.get("/{project_id}/annotations", response_model=list[AnnotationOut])
async def list_annotations(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    q = select(MapAnnotation).where(MapAnnotation.project_id == project_id).order_by(MapAnnotation.created_at)
    return (await db.execute(q)).scalars().all()


@router.post("/{project_id}/annotations", response_model=AnnotationOut, status_code=201)
async def add_annotation(
    project_id: uuid.UUID,
    body: AnnotationIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    if await _count(db, project_id) >= MAX_ANNOTATIONS:
        raise HTTPException(422, "Trop d'annotations sur cette carte (300 au maximum)")
    a = await _annotation(db, project_id, body, user)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="map_annotation",
        object_id=a.id,
        after={"kind": a.kind},
    )
    await db.commit()
    await db.refresh(a)
    return a


async def _get(db: AsyncSession, project_id: uuid.UUID, annotation_id: uuid.UUID) -> MapAnnotation:
    a = await db.get(MapAnnotation, annotation_id)
    if a is None or a.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Annotation introuvable")
    return a


@router.patch("/{project_id}/annotations/{annotation_id}", response_model=AnnotationOut)
async def patch_annotation(
    project_id: uuid.UUID,
    annotation_id: uuid.UUID,
    body: AnnotationPatch,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    a = await _get(db, project_id, annotation_id)
    if a.version != body.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Annotation modifiée entre-temps : rechargez la carte")
    for field in ("x", "y", "w", "h"):
        v = getattr(body, field)
        if v is not None:
            setattr(a, field, v)
    if body.text is not None:
        if a.kind != "note" or not body.text.strip():
            raise HTTPException(422, "Une bulle doit avoir un texte")
        a.data = {**a.data, "text": body.text.strip()}
    a.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="map_annotation",
        object_id=a.id,
        after=body.model_dump(exclude_none=True, exclude={"version"}),
    )
    await db.commit()
    await db.refresh(a)
    return a


@router.delete("/{project_id}/annotations/{annotation_id}", status_code=204)
async def delete_annotation(
    project_id: uuid.UUID,
    annotation_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    a = await _get(db, project_id, annotation_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="map_annotation",
        object_id=a.id,
        before={"kind": a.kind},
    )
    await db.delete(a)
    await db.commit()


# --- Application d'un dessin reconnu ---------------------------------------------------------

Ref = Annotated[str, Field(min_length=1, max_length=64)]
Cell = Annotated[str, Field(max_length=300)]


class SketchItem(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    cells: list[Cell] | None = Field(default=None, max_length=30)


class SketchNode(BaseModel):
    # Identifiant provisoire, utilisé par les autres éléments du dessin pour s'y rattacher.
    ref: Ref
    # Parent : null (racine), identifiant d'une tuile existante, ou ref d'un élément du dessin.
    parent: Ref | None = None
    kind: NodeKind
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    x: Coord | None = None
    y: Coord | None = None
    is_key_point: bool = False
    checklist: list[SketchItem] = Field(default_factory=list, max_length=500)
    columns: list[Annotated[str, Field(max_length=80)]] | None = Field(default=None, max_length=30)


class SketchDep(BaseModel):
    # « before doit être finie avant after » ; chacun est une ref du dessin ou une tuile existante.
    before: Ref
    after: Ref


class SketchApply(BaseModel):
    nodes: list[SketchNode] = Field(default_factory=list, max_length=200)
    dependencies: list[SketchDep] = Field(default_factory=list, max_length=400)
    annotations: list[AnnotationIn] = Field(default_factory=list, max_length=20)


class SketchResult(BaseModel):
    nodes: dict[str, uuid.UUID]
    dependencies: list[dict[str, uuid.UUID]]
    annotations: list[uuid.UUID]


def _uuid(v: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(v)
    except ValueError:
        return None


@router.post("/{project_id}/sketch/apply", response_model=SketchResult, status_code=201)
async def apply_sketch(
    project_id: uuid.UUID,
    body: SketchApply,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Crée d'un coup ce que l'aperçu a validé. Tout ou rien."""
    if not body.nodes and not body.dependencies and not body.annotations:
        raise HTTPException(422, "Rien à appliquer")
    existing = {
        r[0]: r[1]
        for r in (
            await db.execute(select(PlanNode.id, PlanNode.parent_id).where(PlanNode.project_id == project_id))
        ).all()
    }
    refs = {n.ref for n in body.nodes}
    if len(refs) != len(body.nodes):
        raise HTTPException(422, "Deux éléments du dessin portent le même repère")

    def resolve(ref: str) -> uuid.UUID | str:
        if ref in refs:
            return ref
        u = _uuid(ref)
        if u is None or u not in existing:
            raise HTTPException(422, f"Élément du dessin introuvable : {ref}")
        return u

    # Ordre de création : un parent avant ses enfants ; une boucle est refusée.
    by_ref = {n.ref: n for n in body.nodes}
    order: list[SketchNode] = []
    state: dict[str, int] = {}

    def visit(n: SketchNode) -> None:
        if state.get(n.ref) == 2:
            return
        if state.get(n.ref) == 1:
            raise HTTPException(422, "Le dessin forme une boucle de rattachements")
        state[n.ref] = 1
        if n.parent is not None:
            p = resolve(n.parent)
            if isinstance(p, str):
                visit(by_ref[p])
        state[n.ref] = 2
        order.append(n)

    for n in body.nodes:
        visit(n)
    ids: dict[str, uuid.UUID] = {}
    siblings: dict[uuid.UUID | None, int] = {}
    for n in order:
        parent = None if n.parent is None else resolve(n.parent)
        parent_id = ids[parent] if isinstance(parent, str) else parent
        if parent_id not in siblings:
            q = (
                select(func.count())
                .select_from(PlanNode)
                .where(PlanNode.project_id == project_id, PlanNode.parent_id == parent_id)
            )
            siblings[parent_id] = (await db.execute(q)).scalar_one()
        node = PlanNode(
            project_id=project_id,
            parent_id=parent_id,
            position=siblings[parent_id],
            kind=n.kind,
            title=" ".join(n.title.split()),
            description=(n.description or "").strip() or None,
            x=n.x,
            y=n.y,
            is_key_point=n.is_key_point,
        )
        siblings[parent_id] += 1
        width = 0
        if n.columns:
            node.checklist_columns = [" ".join(c.split()) or "—" for c in n.columns]
            width = len(n.columns)
        db.add(node)
        await db.flush()
        seen: set[str] = set()
        for pos, it in enumerate(n.checklist):
            label = " ".join(it.label.split())
            if not label or label.lower() in seen:
                continue
            seen.add(label.lower())
            item = ChecklistItem(node_id=node.id, label=label, position=pos)
            if width and it.cells is not None:
                item.cells = ([" ".join(c.split()) for c in it.cells] + [""] * width)[:width]
            db.add(item)
        ids[n.ref] = node.id

    # Dépendances, sans doublon ni boucle (avec celles déjà sur la carte).
    edges = set(
        (
            await db.execute(
                select(NodeDependency.node_id, NodeDependency.depends_on_id)
                .join(PlanNode, PlanNode.id == NodeDependency.node_id)
                .where(PlanNode.project_id == project_id)
            )
        ).all()
    )
    made: list[dict[str, uuid.UUID]] = []
    for d in body.dependencies:
        b, a = resolve(d.before), resolve(d.after)
        before = ids[b] if isinstance(b, str) else b
        after = ids[a] if isinstance(a, str) else a
        if before == after or (after, before) in edges:
            continue
        if _loops(edges, after, before):
            raise HTTPException(422, "Ce lien créerait une boucle de dépendances")
        edges.add((after, before))
        db.add(NodeDependency(node_id=after, depends_on_id=before))
        made.append({"node_id": after, "depends_on_id": before})

    notes: list[uuid.UUID] = []
    if body.annotations:
        if await _count(db, project_id) + len(body.annotations) > MAX_ANNOTATIONS:
            raise HTTPException(422, "Trop d'annotations sur cette carte (300 au maximum)")
        for a in body.annotations:
            row = await _annotation(db, project_id, a, user)
            await db.flush()
            notes.append(row.id)

    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="sketch_apply",
        object_type="project",
        object_id=project_id,
        after={"nodes": len(ids), "dependencies": len(made), "annotations": len(notes)},
    )
    await db.commit()
    return SketchResult(nodes=ids, dependencies=made, annotations=notes)


def _loops(edges: set[tuple], node: uuid.UUID, before: uuid.UUID) -> bool:
    """Vrai si « before avant node » ferme une boucle : before attend déjà node."""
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


# --- Lecture par le moteur renforcé -----------------------------------------------------------


class ReadIn(BaseModel):
    image: str = Field(max_length=4_200_000)
    # server : moteur de l'installation ; personal : service personnel de l'utilisateur.
    engine: Literal["server", "personal"] = "server"
    mode: ink_engine.Mode = "text"


class ReadOut(BaseModel):
    lines: list[str] = []
    drawing: ink_engine.Drawing | None = None


async def _engine_for(user: User, which: str, db: AsyncSession) -> tuple[ink_engine.EngineSettings, str]:
    """Réglages du moteur choisi et usage de sa clé ; 409 s'il n'est pas utilisable."""
    site = await ink_engine.load(db)
    if which == "server":
        if not ink_engine.ready(site):
            raise HTTPException(409, "Le moteur renforcé n'est pas activé")
        return site, ink_engine.PURPOSE
    mine = ink_engine.load_personal(user.ink_engine)
    if not site.allow_personal:
        raise HTTPException(409, "Les services personnels ne sont pas autorisés sur cette installation")
    if not ink_engine.ready(mine):
        raise HTTPException(409, "Votre service de reconnaissance n'est pas activé")
    if mine.kind in ("ollama", "openai") and mine.url and not site.allow_personal_url:
        raise HTTPException(409, "Adresse personnalisée non autorisée par l'administrateur")
    return mine, ink_engine.PERSONAL_PURPOSE


@router.post("/{project_id}/sketch/read", response_model=ReadOut)
async def read_ink(
    project_id: uuid.UUID,
    body: ReadIn,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    s, purpose = await _engine_for(user, body.engine, db)
    try:
        png = ink_engine.decode_png(body.image)
        if body.mode == "drawing":
            return ReadOut(drawing=await ink_engine.read_drawing(s, png, purpose=purpose))
        return ReadOut(lines=await ink_engine.read(s, png, purpose=purpose))
    except ink_engine.EngineError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e


class EngineState(BaseModel):
    enabled: bool
    personal: bool = False
    personal_allowed: bool = False
    personal_url_allowed: bool = False


@me.get("/ink-engine", response_model=EngineState)
async def engine_state(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """L'aperçu ne propose que les aides prêtes à servir."""
    site = await ink_engine.load(db)
    mine = ink_engine.load_personal(user.ink_engine)
    custom = mine.kind in ("ollama", "openai") and bool(mine.url)
    return EngineState(
        enabled=ink_engine.ready(site),
        personal=site.allow_personal and ink_engine.ready(mine) and (not custom or site.allow_personal_url),
        personal_allowed=site.allow_personal,
        personal_url_allowed=site.allow_personal_url,
    )


# --- Écriture apprise -------------------------------------------------------------------------


class Sample(BaseModel):
    ch: str = Field(min_length=1, max_length=2)
    strokes: list[list[Annotated[float, Field(ge=-10, le=10)]]] = Field(min_length=1, max_length=12)

    @field_validator("strokes")
    @classmethod
    def _pairs(cls, v: list[list[float]]) -> list[list[float]]:
        for s in v:
            if len(s) % 2 or len(s) > 400 or not s:
                raise ValueError("points attendus par paires")
        return [[round(x, 3) for x in s] for s in v]


class Samples(BaseModel):
    samples: list[Sample] = Field(default_factory=list, max_length=600)


@me.get("/ink-samples", response_model=Samples)
async def get_samples(user: User = Depends(current_user)):
    return Samples(samples=[Sample.model_validate(s) for s in (user.ink_samples or [])])


@me.put("/ink-samples", response_model=Samples)
async def put_samples(body: Samples, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    user.ink_samples = [s.model_dump() for s in body.samples] or None
    await db.commit()
    return body


# --- Réglage du moteur renforcé (administrateur) ---------------------------------------------


def _model_name(v: str) -> str:
    # Le nom du modèle entre dans l'adresse chez Gemini : pas de remontée de chemin.
    if ".." in v or v.startswith("/"):
        raise ValueError("nom de modèle invalide")
    return v


class EngineOut(BaseModel):
    enabled: bool
    kind: str
    url: str
    model: str
    timeout: int
    has_key: bool
    can_store_key: bool
    allow_personal: bool = True
    allow_personal_url: bool = False


class EngineIn(BaseModel):
    enabled: bool = False
    kind: ink_engine.Kind = "ollama"
    url: str = Field(default="", max_length=300, pattern=r"^(https?://[^\s]+)?$")
    model: str = Field(default="", max_length=120, pattern=r"^[A-Za-z0-9._:/@+\-]*$")
    timeout: int = Field(default=30, ge=3, le=180)
    # Absent : clé inchangée ; chaîne vide : clé retirée.
    api_key: str | None = Field(default=None, max_length=400)
    allow_personal: bool = True
    allow_personal_url: bool = False

    @field_validator("model")
    @classmethod
    def _model(cls, v: str) -> str:
        return _model_name(v)


def _engine_out(s: ink_engine.EngineSettings) -> EngineOut:
    return EngineOut(
        enabled=s.enabled,
        kind=s.kind,
        url=s.url,
        model=s.model,
        timeout=s.timeout,
        has_key=bool(s.key_enc),
        can_store_key=secretbox.available(),
        allow_personal=s.allow_personal,
        allow_personal_url=s.allow_personal_url,
    )


@admin.get("", response_model=EngineOut)
async def get_engine(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return _engine_out(await ink_engine.load(db))


def _merge(
    cur: ink_engine.EngineSettings, body: EngineIn, purpose: str = ink_engine.PURPOSE
) -> ink_engine.EngineSettings:
    key_enc = cur.key_enc if cur.kind == body.kind else None
    if body.api_key is not None:
        if body.api_key == "":
            key_enc = None
        elif not secretbox.available():
            raise HTTPException(409, "Clé de chiffrement absente : impossible d'enregistrer une clé d'API")
        else:
            key_enc = secretbox.encrypt(body.api_key, purpose)
    url = "" if body.kind in ink_engine.FIXED_URL else body.url
    s = ink_engine.EngineSettings(
        enabled=body.enabled,
        kind=body.kind,
        url=url,
        model=body.model,
        timeout=body.timeout,
        key_enc=key_enc,
        allow_personal=body.allow_personal,
        allow_personal_url=body.allow_personal_url,
    )
    if body.enabled and (not ink_engine.base_url(s) or not body.model):
        raise HTTPException(422, "Adresse et modèle sont obligatoires")
    return s


@admin.put("", response_model=EngineOut)
async def put_engine(
    body: EngineIn, request: Request, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    s = _merge(await ink_engine.load(db), body)
    await ink_engine.save(db, s)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="ink_engine",
        object_type="app_setting",
        object_id=None,
        after={
            "enabled": s.enabled,
            "kind": s.kind,
            "url": s.url,
            "model": s.model,
            "key": bool(s.key_enc),
            "personal": s.allow_personal,
            "personal_url": s.allow_personal_url,
        },
    )
    await db.commit()
    return _engine_out(s)


class EngineTest(EngineIn):
    # Écriture ou dessin tracé dans l'onglet, pour un essai complet (facultatif).
    image: str | None = Field(default=None, max_length=4_200_000)
    mode: ink_engine.Mode = "text"


class EngineTestOut(BaseModel):
    ok: bool
    message: str
    lines: list[str] = []
    drawing: ink_engine.Drawing | None = None
    at: datetime


async def _try(s: ink_engine.EngineSettings, body: EngineTest, purpose: str) -> EngineTestOut:
    now = datetime.now(UTC)
    try:
        message = await ink_engine.check(s, purpose=purpose)
        if not body.image:
            return EngineTestOut(ok=True, message=message, at=now)
        png = ink_engine.decode_png(body.image)
        if body.mode == "drawing":
            d = await ink_engine.read_drawing(s, png, purpose=purpose)
            return EngineTestOut(ok=True, message="Lecture réussie", drawing=d, at=now)
        lines = await ink_engine.read(s, png, purpose=purpose)
        return EngineTestOut(ok=True, message="Lecture réussie", lines=lines, at=now)
    except ink_engine.EngineError as e:
        return EngineTestOut(ok=False, message=str(e), at=now)


@admin.post("/test", response_model=EngineTestOut)
async def test_engine(body: EngineTest, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Essaie les réglages saisis (pas encore enregistrés) : connexion, modèle, puis lecture."""
    s = _merge(await ink_engine.load(db), body).model_copy(update={"enabled": True})
    return await _try(s, body, ink_engine.PURPOSE)


# --- Service personnel (chaque utilisateur, avec son propre compte) ---------------------------


class PersonalIn(BaseModel):
    enabled: bool = False
    kind: ink_engine.Kind = "openai"
    url: str = Field(default="", max_length=300, pattern=r"^(https?://[^\s]+)?$")
    model: str = Field(default="", max_length=120, pattern=r"^[A-Za-z0-9._:/@+\-]*$")
    timeout: int = Field(default=45, ge=3, le=180)
    api_key: str | None = Field(default=None, max_length=400)

    @field_validator("model")
    @classmethod
    def _model(cls, v: str) -> str:
        return _model_name(v)


class PersonalOut(BaseModel):
    enabled: bool
    kind: str
    url: str
    model: str
    timeout: int
    has_key: bool
    can_store_key: bool
    allowed: bool
    url_allowed: bool


class PersonalTest(PersonalIn):
    image: str | None = Field(default=None, max_length=4_200_000)
    mode: ink_engine.Mode = "text"


def _personal_out(s: ink_engine.EngineSettings, site: ink_engine.EngineSettings) -> PersonalOut:
    return PersonalOut(
        enabled=s.enabled,
        kind=s.kind,
        url=s.url,
        model=s.model,
        timeout=s.timeout,
        has_key=bool(s.key_enc),
        can_store_key=secretbox.available(),
        allowed=site.allow_personal,
        url_allowed=site.allow_personal_url,
    )


async def _personal_merge(user: User, body: PersonalIn, db: AsyncSession) -> ink_engine.EngineSettings:
    site = await ink_engine.load(db)
    if not site.allow_personal:
        raise HTTPException(403, "Les services personnels ne sont pas autorisés sur cette installation")
    if body.kind in ("ollama", "openai") and body.url and not site.allow_personal_url:
        raise HTTPException(403, "Adresse personnalisée non autorisée par l'administrateur")
    if body.kind == "ollama" and not site.allow_personal_url:
        raise HTTPException(403, "Adresse personnalisée non autorisée par l'administrateur")
    cur = ink_engine.load_personal(user.ink_engine)
    merged = _merge(
        cur,
        EngineIn(
            enabled=body.enabled,
            kind=body.kind,
            url=body.url,
            model=body.model,
            timeout=body.timeout,
            api_key=body.api_key,
            allow_personal=False,
            allow_personal_url=False,
        ),
        ink_engine.PERSONAL_PURPOSE,
    )
    return merged


@me.get("/ink-engine/personal", response_model=PersonalOut)
async def get_personal(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return _personal_out(ink_engine.load_personal(user.ink_engine), await ink_engine.load(db))


@me.put("/ink-engine/personal", response_model=PersonalOut)
async def put_personal(
    body: PersonalIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    s = await _personal_merge(user, body, db)
    user.ink_engine = s.model_dump(mode="json")
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="ink_engine_personal",
        object_type="user",
        object_id=user.id,
        after={"enabled": s.enabled, "kind": s.kind, "url": s.url, "model": s.model, "key": bool(s.key_enc)},
    )
    await db.commit()
    return _personal_out(s, await ink_engine.load(db))


@me.delete("/ink-engine/personal", status_code=204)
async def delete_personal(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Oublie le service et sa clé."""
    user.ink_engine = None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="ink_engine_personal",
        object_type="user",
        object_id=user.id,
        after={"enabled": False, "removed": True},
    )
    await db.commit()


@me.post("/ink-engine/personal/test", response_model=EngineTestOut)
async def test_personal(body: PersonalTest, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Essaie les réglages saisis (pas encore enregistrés) avec la clé donnée ou celle déjà gardée."""
    s = (await _personal_merge(user, body, db)).model_copy(update={"enabled": True})
    return await _try(s, EngineTest(image=body.image, mode=body.mode), ink_engine.PERSONAL_PURPOSE)
