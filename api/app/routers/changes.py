"""Demandes de changement (RFC), fenêtres de maintenance et périodes de gel.

Les règles (cycle, qui approuve, créneaux) sont décrites dans app/changes.py. Les routes d'une
demande précise sont rangées sous /changes/{id} : un membre du comité des changements doit
pouvoir la lire et l'approuver sans avoir de rôle sur l'intervention elle-même.

Toute action passe par le journal d'audit (object_type « change_request » ou « change_window »)
et prévient les personnes concernées (événement de notification « change »).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, notify
from .. import changes as rules
from ..acceptance import project_people
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, project_role, require
from ..models import (
    Acceptance,
    Asset,
    ChangeRequest,
    ChangeWindow,
    PlanNode,
    Project,
    ProjectRole,
    SubnetPlan,
    User,
)
from ..security import Action, is_allowed
from ..teams import project_roles

router = APIRouter(tags=["changements"])

MAX_APPROVERS = 20
MAX_CHANGES = 200
MAX_WINDOWS = 500
LONG = 8000

Category = Literal["standard", "normal", "urgent"]

TEXT = {
    "fr": {
        "submitted_title": "Changement à approuver : {ref} {title}",
        "submitted_body": "{who} soumet « {title} » ({project}).",
        "approuve_title": "Changement approuvé : {ref} {title}",
        "refuse_title": "Changement refusé : {ref} {title}",
        "decided_body": "{who} : {comment}",
        "decided_nocomment": "{who} a donné son avis.",
        "standard_body": "Changement standard, pré-approuvé.",
    },
    "en": {
        "submitted_title": "Change to approve: {ref} {title}",
        "submitted_body": "{who} submits “{title}” ({project}).",
        "approuve_title": "Change approved: {ref} {title}",
        "refuse_title": "Change refused: {ref} {title}",
        "decided_body": "{who}: {comment}",
        "decided_nocomment": "{who} gave their opinion.",
        "standard_body": "Standard change, pre-approved.",
    },
}

# Textes de préremplissage, dans la langue de la personne qui crée la demande
PREFILL = {
    "fr": {
        "description": "Intervention {code} : {title}.",
        "services": "Plans d'adressage : {plans}. {assets} équipement(s) concerné(s).",
        "rollback_none": "À écrire : aucune tâche de la carte n'a encore de plan de retour arrière.",
        "tests": "Check-lists de la carte : {items} point(s) de contrôle, dont {blocking} bloquant(s).",
    },
    "en": {
        "description": "Intervention {code}: {title}.",
        "services": "Addressing plans: {plans}. {assets} device(s) involved.",
        "rollback_none": "To write: no task on the map has a rollback plan yet.",
        "tests": "Map checklists: {items} checkpoint(s), {blocking} of them blocking.",
    },
}


def _t(lang: str, key: str, **kw) -> str:
    return TEXT.get(lang, TEXT["fr"])[key].format(**kw)


# --- Schémas ------------------------------------------------------------------------------------


class Person(BaseModel):
    id: uuid.UUID
    name: str


class ApprovalOut(BaseModel):
    by: Person | None = None
    decision: str
    comment: str | None = None
    at: datetime


class HistoryOut(BaseModel):
    at: datetime
    by: str | None = None
    action: str
    state: str | None = None
    round: int = 1
    comment: str | None = None


class IssueOut(BaseModel):
    code: str
    blocking: bool
    detail: str = ""
    at: datetime | None = None


class ChangeOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    project_code: str
    project_title: str
    ref: str
    number: int
    version: int
    title: str
    category: str
    state: str
    description: str | None = None
    reason: str | None = None
    impact: str | None = None
    services: str | None = None
    rollback: str | None = None
    tests: str | None = None
    communication: str | None = None
    risk_probability: int
    risk_impact: int
    risk_level: str
    downtime_min: int | None = None
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    cab_at: datetime | None = None
    requested_by: Person | None = None
    submitted_at: datetime | None = None
    round: int
    approvers: list[Person] = []
    # Approbateurs effectifs (désignés, comité ou chefs de projet) et nombre d'avis favorables requis
    board: list[Person] = []
    board_source: str = "chefs"
    needed: int = 1
    approvals: list[ApprovalOut] = []
    decided_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    outcome: str | None = None
    review: str | None = None
    history: list[HistoryOut] = []
    issues: list[IssueOut] = []
    # Recette de toute l'intervention, pour la clôture
    acceptance: str | None = None
    can_edit: bool = False
    can_submit: bool = False
    can_decide: bool = False
    can_revise: bool = False
    can_cancel: bool = False
    can_start: bool = False
    can_finish: bool = False
    can_delete: bool = False
    # Choisir les approbateurs : chefs de projet et administrateurs seulement (le demandeur
    # ne désigne pas qui va valider sa propre demande)
    can_designate: bool = False
    my_decision: str | None = None


class ChangeList(BaseModel):
    items: list[ChangeOut]
    can_create: bool
    people: list[Person]


class ChangeIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: Category = "normal"
    # Préremplir depuis l'intervention (fenêtre, adressage, retour arrière, check-lists)
    prefill: bool = True


class ChangePatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    category: Category | None = None
    description: str | None = Field(default=None, max_length=LONG)
    reason: str | None = Field(default=None, max_length=LONG)
    impact: str | None = Field(default=None, max_length=LONG)
    services: str | None = Field(default=None, max_length=LONG)
    rollback: str | None = Field(default=None, max_length=LONG)
    tests: str | None = Field(default=None, max_length=LONG)
    communication: str | None = Field(default=None, max_length=LONG)
    risk_probability: int | None = Field(default=None, ge=1, le=5)
    risk_impact: int | None = Field(default=None, ge=1, le=5)
    downtime_min: int | None = Field(default=None, ge=0, le=60 * 24 * 30)
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    cab_at: datetime | None = None
    approvers: list[uuid.UUID] | None = Field(default=None, max_length=MAX_APPROVERS)


class DecisionIn(BaseModel):
    decision: Literal["approuve", "refuse"]
    comment: str | None = Field(default=None, max_length=4000)


class CommentIn(BaseModel):
    comment: str | None = Field(default=None, max_length=4000)


class FinishIn(BaseModel):
    outcome: Literal["succes", "partiel", "echec", "retour_arriere"]
    review: str | None = Field(default=None, max_length=LONG)


class WindowIn(BaseModel):
    project_id: uuid.UUID | None = None
    kind: Literal["maintenance", "gel"]
    title: str = Field(min_length=1, max_length=160)
    starts_at: datetime
    ends_at: datetime
    weekly: bool = False
    until: datetime | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _order(self) -> "WindowIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("la fin doit venir après le début")
        if self.weekly and self.ends_at - self.starts_at > timedelta(days=7):
            raise ValueError("un créneau hebdomadaire dure au plus une semaine")
        return self


class WindowPatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=160)
    kind: Literal["maintenance", "gel"] | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    weekly: bool | None = None
    until: datetime | None = None
    notes: str | None = Field(default=None, max_length=4000)


class WindowOut(BaseModel):
    id: uuid.UUID
    version: int
    project_id: uuid.UUID | None
    project_code: str | None = None
    kind: str
    title: str
    starts_at: datetime
    ends_at: datetime
    weekly: bool
    until: datetime | None = None
    notes: str | None = None
    can_edit: bool = False


class Slot(BaseModel):
    window_id: uuid.UUID
    kind: str
    title: str
    project_code: str | None = None
    starts_at: datetime
    ends_at: datetime


class Calendar(BaseModel):
    start: datetime
    end: datetime
    slots: list[Slot]
    changes: list[ChangeOut]


class Overview(BaseModel):
    items: list[ChangeOut]
    to_decide: int
    windows: list[WindowOut]
    # Peut créer une fenêtre commune à toutes les interventions
    can_manage_global: bool
    policy: custom.ChangePolicy


# --- Accès --------------------------------------------------------------------------------------


class Access(BaseModel):
    role: ProjectRole | None
    bypass: bool

    @property
    def can_view(self) -> bool:
        return self.bypass or self.role is not None

    @property
    def progress(self) -> bool:
        return is_allowed(self.role, Action.update_progress, is_admin=self.bypass)

    @property
    def lead(self) -> bool:
        return self.bypass or self.role == ProjectRole.chef_projet


async def _access(db: AsyncSession, project_id: uuid.UUID, user: User) -> Access:
    return Access(role=await project_role(db, project_id, user), bypass=admin_bypass(user))


async def _get(db: AsyncSession, change_id: uuid.UUID, user: User) -> tuple[ChangeRequest, Access, rules.Board]:
    """Demande visible par les personnes de l'intervention et par ses approbateurs."""
    ch = await db.get(ChangeRequest, change_id)
    if ch is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande de changement introuvable")
    project = await db.get(Project, ch.project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande de changement introuvable")
    acc = await _access(db, ch.project_id, user)
    b = await rules.board(db, ch)
    if not acc.can_view and user.id not in b.people:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande de changement introuvable")
    return ch, acc, b


async def _names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())


async def _candidates(db: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """Comptes actifs ayant un rôle sur l'intervention, et membres du comité."""
    ids = set(await project_people(db, project_id))
    ids |= rules._uuids((await custom.load(db, "changes")).cab)
    if not ids:
        return {}
    q = select(User.id, User.display_name).where(
        User.id.in_(ids), User.is_active, User.has_login, User.deleted_at.is_(None)
    )
    return dict((await db.execute(q)).all())


async def _out(
    db: AsyncSession,
    ch: ChangeRequest,
    user: User,
    acc: Access,
    b: rules.Board,
    project: Project | None = None,
    with_issues: bool = True,
) -> ChangeOut:
    project = project or await db.get(Project, ch.project_id)
    chosen = rules.designated(ch)
    wanted = chosen | b.people | {ch.requested_by}
    wanted |= {uuid.UUID(a["by"]) for a in ch.approvals or [] if a.get("by")}
    wanted |= {uuid.UUID(h["by"]) for h in ch.history or [] if h.get("by")}
    names = await _names(db, {u for u in wanted if u})

    def person(uid: uuid.UUID | str | None) -> Person | None:
        if not uid:
            return None
        uid = uid if isinstance(uid, uuid.UUID) else uuid.UUID(str(uid))
        return Person(id=uid, name=names[uid]) if uid in names else None

    def people(ids: set[uuid.UUID]) -> list[Person]:
        return sorted((p for p in (person(u) for u in ids) if p), key=lambda p: p.name.lower())

    mine = ch.requested_by == user.id
    owner = mine or acc.lead
    decide = await rules.can_decide(db, ch, user, b)
    my = next((a["decision"] for a in ch.approvals or [] if a.get("by") == str(user.id)), None)
    issues = await rules.slot_issues(db, ch) if with_issues and ch.state in ("brouillon", "soumis", "approuve") else []
    acceptance = (
        await db.execute(
            select(Acceptance.state).where(Acceptance.project_id == ch.project_id, Acceptance.node_id.is_(None))
        )
    ).scalar_one_or_none()
    return ChangeOut(
        id=ch.id,
        project_id=ch.project_id,
        project_code=project.code,
        project_title=project.title,
        ref=rules.ref(ch),
        number=ch.number,
        version=ch.version,
        title=ch.title,
        category=ch.category,
        state=ch.state,
        description=ch.description,
        reason=ch.reason,
        impact=ch.impact,
        services=ch.services,
        rollback=ch.rollback,
        tests=ch.tests,
        communication=ch.communication,
        risk_probability=ch.risk_probability,
        risk_impact=ch.risk_impact,
        risk_level=rules.risk_level(ch.risk_probability, ch.risk_impact),
        downtime_min=ch.downtime_min,
        planned_start=ch.planned_start,
        planned_end=ch.planned_end,
        cab_at=ch.cab_at,
        requested_by=person(ch.requested_by),
        submitted_at=ch.submitted_at,
        round=ch.round,
        approvers=people(chosen),
        board=people(b.people),
        board_source=b.source,
        needed=b.needed,
        approvals=[
            ApprovalOut(by=person(a.get("by")), decision=a["decision"], comment=a.get("comment"), at=a["at"])
            for a in ch.approvals or []
        ],
        decided_at=ch.decided_at,
        started_at=ch.started_at,
        finished_at=ch.finished_at,
        outcome=ch.outcome,
        review=ch.review,
        history=[
            HistoryOut(
                at=h["at"],
                by=names.get(uuid.UUID(h["by"])) if h.get("by") else None,
                action=h["action"],
                state=h.get("state"),
                round=h.get("round", 1),
                comment=h.get("comment"),
            )
            for h in ch.history or []
        ],
        issues=[IssueOut(code=i.code, blocking=i.blocking, detail=i.detail, at=i.at) for i in issues],
        acceptance=acceptance.value if acceptance is not None else None,
        can_edit=ch.state == "brouillon" and owner,
        can_designate=ch.state == "brouillon" and acc.lead,
        can_submit=ch.state == "brouillon" and owner,
        can_decide=decide and my is None,
        can_revise=ch.state in ("soumis", "refuse", "approuve") and owner,
        can_cancel=ch.state in ("brouillon", "soumis", "approuve", "refuse") and owner,
        can_start=ch.state == "approuve" and acc.progress,
        can_finish=ch.state == "en_cours" and acc.progress,
        can_delete=ch.state in ("brouillon", "annule") and owner,
        my_decision=my,
    )


async def _record(db, user, request, action: str, ch: ChangeRequest, before=None, after=None) -> None:
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type="change_request",
        object_id=ch.id,
        before=before,
        after={"project_id": str(ch.project_id), "ref": rules.ref(ch), "state": ch.state, **(after or {})},
    )


async def _notify(
    db: AsyncSession,
    outbox: notify.Outbox,
    ch: ChangeRequest,
    actor: User,
    recipients: set[uuid.UUID],
    title_key: str,
    body_key: str,
    **kw,
) -> None:
    project = await db.get(Project, ch.project_id)
    cfg = await outbox.config(db)

    def build(lang: str) -> notify.Message:
        return notify.Message(
            event="change",
            title=_t(lang, title_key, ref=rules.ref(ch), title=ch.title),
            body=_t(lang, body_key, who=actor.display_name, title=ch.title, project=project.code, **kw),
            project_id=str(project.id),
            project_code=project.code,
            project_title=project.title,
            link=notify.link(cfg, project.id),
        )

    await notify.emit(db, outbox, recipients=recipients, actor_id=actor.id, build=build)


async def _done(db: AsyncSession, ch: ChangeRequest, user: User, background: BackgroundTasks, outbox=None):
    await db.commit()
    if outbox is not None:
        background.add_task(outbox.flush)
    await db.refresh(ch)
    ch, acc, b = await _get(db, ch.id, user)
    return await _out(db, ch, user, acc, b)


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _owner(ch: ChangeRequest, user: User, acc: Access) -> bool:
    return ch.requested_by == user.id or acc.lead


# --- Préremplissage -----------------------------------------------------------------------------


async def prefill(db: AsyncSession, project: Project, ch: ChangeRequest, lang: str) -> None:
    """Remplit la demande depuis l'intervention : créneau, adressage, retour arrière, contrôles."""
    T = PREFILL.get(lang, PREFILL["fr"])
    ch.description = T["description"].format(code=project.code, title=project.title)
    ch.planned_start, ch.planned_end = project.window_start, project.window_end
    plans = list((await db.execute(select(SubnetPlan.label).where(SubnetPlan.project_id == project.id))).scalars())
    assets = (
        await db.execute(select(func.count()).select_from(Asset).where(Asset.project_id == project.id))
    ).scalar_one()
    if plans or assets:
        ch.services = T["services"].format(plans=", ".join(plans) or "—", assets=assets)
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == project.id))).scalars())
    order = _tree_order(nodes)
    nodes.sort(key=lambda n: order.get(n.id, 0))
    steps = [
        f"- {n.title}" + (f" ({n.rollback_min} min)" if n.rollback_min else "") + f" : {n.rollback_plan.strip()}"
        for n in reversed(nodes)
        if (n.rollback_plan or "").strip()
    ]
    ch.rollback = "\n".join(steps) if steps else T["rollback_none"]
    items = [c for n in nodes for c in n.checklist]
    if items:
        ch.tests = T["tests"].format(items=len(items), blocking=sum(1 for c in items if c.is_blocking))
    downtime = sum(n.duration_min or 0 for n in nodes if n.is_key_point)
    ch.downtime_min = downtime or None


def _tree_order(nodes: list[PlanNode]) -> dict[uuid.UUID, int]:
    children: dict = {}
    for n in nodes:
        children.setdefault(n.parent_id, []).append(n)
    out: dict[uuid.UUID, int] = {}

    def walk(parent) -> None:
        for n in sorted(children.get(parent, []), key=lambda n: (n.position, n.title)):
            if n.id in out:
                continue
            out[n.id] = len(out)
            walk(n.id)

    walk(None)
    return out


# --- Demandes d'une intervention ----------------------------------------------------------------


@router.get("/projects/{project_id}/changes", response_model=ChangeList)
async def list_changes(
    project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    project = await db.get(Project, project_id)
    acc = await _access(db, project_id, user)
    policy = await custom.load(db, "changes")
    out = []
    for ch in await rules.project_changes(db, project_id):
        out.append(await _out(db, ch, user, acc, await rules.board(db, ch, policy), project))
    people = await _candidates(db, project_id)
    return ChangeList(
        items=out,
        can_create=acc.progress,
        people=sorted((Person(id=k, name=v) for k, v in people.items()), key=lambda p: p.name.lower()),
    )


@router.post("/projects/{project_id}/changes", response_model=ChangeOut, status_code=201)
async def create_change(
    project_id: uuid.UUID,
    body: ChangeIn,
    request: Request,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(Project, project_id)
    count = (
        await db.execute(select(func.count()).select_from(ChangeRequest).where(ChangeRequest.project_id == project_id))
    ).scalar_one()
    if count >= MAX_CHANGES:
        raise HTTPException(422, "Trop de demandes de changement sur cette intervention")
    last = (
        await db.execute(select(func.max(ChangeRequest.number)).where(ChangeRequest.project_id == project_id))
    ).scalar_one()
    ch = ChangeRequest(
        project_id=project_id,
        number=(last or 0) + 1,
        title=body.title.strip(),
        category=body.category,
        state="brouillon",
        requested_by=user.id,
        approvers=[],
        approvals=[],
        history=[],
    )
    if body.prefill:
        await prefill(db, project, ch, user.lang or "fr")
    db.add(ch)
    await db.flush()
    rules.log(ch, user, "create")
    await _record(db, user, request, "create", ch, after={"title": ch.title, "category": ch.category})
    await db.commit()
    ch, acc, b = await _get(db, ch.id, user)
    return await _out(db, ch, user, acc, b, project)


# --- Une demande --------------------------------------------------------------------------------


@router.get("/changes/{change_id}", response_model=ChangeOut)
async def get_change(change_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    ch, acc, b = await _get(db, change_id, user)
    return await _out(db, ch, user, acc, b)


@router.patch("/changes/{change_id}", response_model=ChangeOut)
async def update_change(
    change_id: uuid.UUID,
    body: ChangePatch,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    ch, acc, _ = await _get(db, change_id, user)
    if not _owner(ch, user, acc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet modifient la demande")
    if ch.state != "brouillon":
        raise HTTPException(status.HTTP_409_CONFLICT, "Repassez la demande en brouillon pour la modifier")
    if body.version != ch.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "La demande a été modifiée entre-temps, rechargez-la")
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    if "approvers" in changes:
        ids = changes.pop("approvers") or []
        if not acc.lead and [str(i) for i in ids] != list(ch.approvers or []):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls les chefs de projet choisissent les approbateurs")
        if ch.requested_by is not None and ch.requested_by in ids:
            raise HTTPException(422, "Le demandeur ne peut pas approuver sa propre demande")
        allowed = await _candidates(db, ch.project_id)
        if any(i not in allowed for i in ids):
            raise HTTPException(422, "Un approbateur doit avoir un compte, et un rôle sur l'intervention ou au CAB")
        ch.approvers = list(dict.fromkeys(str(i) for i in ids))
        changes["approvers"] = ch.approvers
    for key, value in changes.items():
        if key == "approvers":
            continue
        if isinstance(value, str):
            value = value.strip() if key == "title" else _clean(value)
        if key in ("title", "category", "risk_probability", "risk_impact") and value is None:
            continue
        setattr(ch, key, value)
    ch.version += 1
    await _record(db, user, request, "update", ch, after={"fields": sorted(changes)})
    return await _done(db, ch, user, background)


@router.delete("/changes/{change_id}", status_code=204)
async def delete_change(
    change_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    ch, acc, _ = await _get(db, change_id, user)
    if not _owner(ch, user, acc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet modifient la demande")
    if ch.state not in ("brouillon", "annule"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Seule une demande en brouillon ou annulée se supprime")
    await _record(db, user, request, "delete", ch, before={"title": ch.title})
    await db.delete(ch)
    await db.commit()


@router.post("/changes/{change_id}/submit", response_model=ChangeOut)
async def submit_change(
    change_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    ch, acc, _ = await _get(db, change_id, user)
    if not _owner(ch, user, acc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet modifient la demande")
    if ch.state != "brouillon":
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette demande a déjà été soumise")
    issues = await rules.slot_issues(db, ch)
    if any(i.code == "dates" for i in issues):
        raise HTTPException(422, "Indiquez le début et la fin prévus du changement")
    frozen = next((i for i in issues if i.code == "gel" and i.blocking), None)
    if frozen:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Créneau en période de gel ({frozen.detail}) : seul un changement urgent peut passer",
        )
    outbox = notify.Outbox()
    ch.submitted_at = rules.now()
    ch.approvals = []
    if ch.category == "standard" and acc.lead:
        # Changement standard (préapprouvé) : seulement sur décision d'un chef de projet ou d'un
        # administrateur. Proposé par quelqu'un d'autre, il suit le circuit normal d'approbation.
        ch.state = "approuve"
        ch.decided_at = ch.submitted_at
        rules.log(ch, user, "submit")
        rules.log(ch, None, "preapproved")
        await _notify(
            db, outbox, ch, user, await notify.project_leads(db, ch.project_id), "approuve_title", "standard_body"
        )
    else:
        ch.state = "soumis"
        rules.log(ch, user, "submit")
        b = await rules.board(db, ch)
        await _notify(db, outbox, ch, user, b.people, "submitted_title", "submitted_body")
    ch.version += 1
    await _record(db, user, request, "submit", ch, after={"warnings": [i.code for i in issues]})
    return await _done(db, ch, user, background, outbox)


@router.post("/changes/{change_id}/decision", response_model=ChangeOut)
async def decide_change(
    change_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    ch, _, b = await _get(db, change_id, user)
    if ch.state != "soumis":
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette demande n'attend pas d'avis")
    if not await rules.can_decide(db, ch, user, b):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous n'êtes pas approbateur de ce changement")
    if any(a.get("by") == str(user.id) for a in ch.approvals or []):
        raise HTTPException(status.HTTP_409_CONFLICT, "Vous avez déjà donné votre avis sur ce passage")
    comment = _clean(body.comment)
    if body.decision == "refuse" and not comment:
        raise HTTPException(422, "Dites pourquoi le changement est refusé")
    ch.approvals = [
        *(ch.approvals or []),
        {"by": str(user.id), "decision": body.decision, "comment": comment, "at": rules.now().isoformat()},
    ]
    rules.log(ch, user, body.decision, comment)
    yes, no = rules.tally(ch)
    outbox = notify.Outbox()
    final = None
    if no:
        final = "refuse"
    elif yes >= b.needed or admin_bypass(user) and user.id not in b.people:
        # L'administrateur tranche seul quand il intervient hors du comité.
        final = "approuve"
    if final:
        ch.state = final
        ch.decided_at = rules.now()
        rules.log(ch, None, f"decided_{final}")
        tell = ({ch.requested_by} if ch.requested_by else set()) | await notify.project_leads(db, ch.project_id)
        await _notify(
            db,
            outbox,
            ch,
            user,
            tell,
            f"{final}_title",
            "decided_body" if comment else "decided_nocomment",
            comment=comment or "",
        )
    ch.version += 1
    await _record(db, user, request, "decision", ch, after={"decision": body.decision, "yes": yes, "no": no})
    return await _done(db, ch, user, background, outbox)


@router.post("/changes/{change_id}/revise", response_model=ChangeOut)
async def revise_change(
    change_id: uuid.UUID,
    body: CommentIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Repasse la demande en brouillon pour la modifier : nouveau passage, les avis tombent."""
    ch, acc, _ = await _get(db, change_id, user)
    if not _owner(ch, user, acc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet modifient la demande")
    if ch.state not in ("soumis", "refuse", "approuve"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Cette demande ne peut plus être revue")
    ch.state = "brouillon"
    ch.round += 1
    ch.approvals = []
    ch.decided_at = None
    ch.version += 1
    rules.log(ch, user, "revise", _clean(body.comment))
    await _record(db, user, request, "revise", ch)
    return await _done(db, ch, user, background)


@router.post("/changes/{change_id}/cancel", response_model=ChangeOut)
async def cancel_change(
    change_id: uuid.UUID,
    body: CommentIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    ch, acc, _ = await _get(db, change_id, user)
    if not _owner(ch, user, acc):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet modifient la demande")
    if ch.state in ("en_cours", "termine", "annule"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Un changement commencé ne s'annule plus : terminez-le")
    ch.state = "annule"
    ch.version += 1
    rules.log(ch, user, "cancel", _clean(body.comment))
    await _record(db, user, request, "cancel", ch)
    return await _done(db, ch, user, background)


@router.post("/changes/{change_id}/start", response_model=ChangeOut)
async def start_change(
    change_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    ch, acc, _ = await _get(db, change_id, user)
    if not acc.progress:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour ce rôle")
    if ch.state != "approuve":
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un changement approuvé peut commencer")
    ch.state = "en_cours"
    ch.started_at = rules.now()
    ch.version += 1
    rules.log(ch, user, "start")
    await _record(db, user, request, "start", ch)
    return await _done(db, ch, user, background)


@router.post("/changes/{change_id}/finish", response_model=ChangeOut)
async def finish_change(
    change_id: uuid.UUID,
    body: FinishIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    ch, acc, _ = await _get(db, change_id, user)
    if not acc.progress:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour ce rôle")
    if ch.state != "en_cours":
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un changement en cours peut être terminé")
    review = _clean(body.review)
    if body.outcome != "succes" and not review:
        raise HTTPException(422, "Racontez ce qui s'est passé dans le bilan")
    ch.state = "termine"
    ch.outcome = body.outcome
    ch.review = review
    ch.finished_at = rules.now()
    ch.version += 1
    rules.log(ch, user, "finish", review, outcome=body.outcome)
    await _record(db, user, request, "finish", ch, after={"outcome": body.outcome})
    return await _done(db, ch, user, background)


# --- Vue d'ensemble (comité des changements) ----------------------------------------------------


async def _visible_projects(db: AsyncSession, user: User) -> dict[uuid.UUID, Project]:
    q = select(Project).where(Project.deleted_at.is_(None))
    if not admin_bypass(user):
        roles = await project_roles(db, user.id)
        q = q.where(Project.id.in_(list(roles) or [uuid.uuid4()]))
    return {p.id: p for p in (await db.execute(q)).scalars()}


async def _window_out(w: ChangeWindow, user: User, codes: dict, leads: set[uuid.UUID]) -> WindowOut:
    can = admin_bypass(user) if w.project_id is None else (admin_bypass(user) or w.project_id in leads)
    return WindowOut(
        id=w.id,
        version=w.version,
        project_id=w.project_id,
        project_code=codes.get(w.project_id),
        kind=w.kind,
        title=w.title,
        starts_at=w.starts_at,
        ends_at=w.ends_at,
        weekly=w.weekly,
        until=w.until,
        notes=w.notes,
        can_edit=can,
    )


async def _lead_projects(db: AsyncSession, user: User) -> set[uuid.UUID]:
    roles = await project_roles(db, user.id)
    return {pid for pid, role in roles.items() if role == ProjectRole.chef_projet}


@router.get("/changes", response_model=Overview)
async def overview(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Toutes les demandes que la personne peut voir, celles qu'elle doit approuver en tête."""
    projects = await _visible_projects(db, user)
    policy = await custom.load(db, "changes")
    rows = list(
        (
            await db.execute(
                select(ChangeRequest).where(ChangeRequest.state != "brouillon").order_by(ChangeRequest.planned_start)
            )
        ).scalars()
    )
    # Brouillons : seulement ceux des interventions visibles
    rows += list(
        (
            await db.execute(
                select(ChangeRequest).where(
                    ChangeRequest.state == "brouillon", ChangeRequest.project_id.in_(list(projects) or [uuid.uuid4()])
                )
            )
        ).scalars()
    )
    items: list[ChangeOut] = []
    for ch in rows:
        b = await rules.board(db, ch, policy)
        if ch.project_id not in projects and user.id not in b.people:
            continue
        project = projects.get(ch.project_id) or await db.get(Project, ch.project_id)
        if project is None or project.deleted_at is not None:
            continue
        acc = await _access(db, ch.project_id, user)
        items.append(await _out(db, ch, user, acc, b, project, with_issues=ch.state == "soumis"))
    items.sort(key=lambda c: (not c.can_decide, rules.aware(c.planned_start) or datetime.max.replace(tzinfo=UTC)))
    leads = await _lead_projects(db, user)
    codes = {pid: p.code for pid, p in projects.items()}
    wq = select(ChangeWindow).where(
        ChangeWindow.project_id.is_(None) | ChangeWindow.project_id.in_(list(projects) or [uuid.uuid4()])
    )
    windows = [
        await _window_out(w, user, codes, leads)
        for w in (await db.execute(wq.order_by(ChangeWindow.starts_at))).scalars()
    ]
    return Overview(
        items=items,
        to_decide=sum(1 for c in items if c.can_decide),
        windows=windows,
        can_manage_global=admin_bypass(user) or user.is_admin,
        policy=policy,
    )


@router.get("/changes-calendar", response_model=Calendar)
async def calendar(
    start: datetime = Query(...),
    end: datetime = Query(...),
    project_id: uuid.UUID | None = None,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    start, end = rules.aware(start), rules.aware(end)
    if end <= start or end - start > timedelta(days=400):
        raise HTTPException(422, "Période de calendrier invalide (400 jours au plus)")
    projects = await _visible_projects(db, user)
    if project_id is not None and project_id not in projects:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    wanted = [project_id] if project_id else list(projects)
    scope = ChangeWindow.project_id.is_(None) | ChangeWindow.project_id.in_(wanted or [uuid.uuid4()])
    wq = select(ChangeWindow).where(scope)
    codes = {pid: p.code for pid, p in projects.items()}
    slots = []
    for w in (await db.execute(wq)).scalars():
        for s, e in rules.occurrences(w, start, end):
            slots.append(
                Slot(
                    window_id=w.id,
                    kind=w.kind,
                    title=w.title,
                    project_code=codes.get(w.project_id),
                    starts_at=s,
                    ends_at=e,
                )
            )
    slots.sort(key=lambda s: s.starts_at)
    cq = select(ChangeRequest).where(
        ChangeRequest.project_id.in_(wanted or [uuid.uuid4()]),
        ChangeRequest.planned_start < end,
        ChangeRequest.planned_end > start,
        ChangeRequest.state != "annule",
    )
    policy = await custom.load(db, "changes")
    out = []
    for ch in (await db.execute(cq.order_by(ChangeRequest.planned_start))).scalars():
        acc = await _access(db, ch.project_id, user)
        out.append(await _out(db, ch, user, acc, await rules.board(db, ch, policy), projects[ch.project_id], False))
    return Calendar(start=start, end=end, slots=slots, changes=out)


# --- Fenêtres de maintenance et périodes de gel -------------------------------------------------


async def _can_manage_window(db: AsyncSession, user: User, project_id: uuid.UUID | None) -> None:
    if project_id is None:
        if not user.is_admin:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs")
        return
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    acc = await _access(db, project_id, user)
    if not acc.can_view:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    if not acc.lead:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour ce rôle")


async def _window_record(db, user, request, action: str, w: ChangeWindow, before=None) -> None:
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type="change_window",
        object_id=w.id,
        before=before,
        after={
            "kind": w.kind,
            "title": w.title,
            "project_id": str(w.project_id) if w.project_id else None,
            "starts_at": w.starts_at.isoformat() if w.starts_at else None,
            "ends_at": w.ends_at.isoformat() if w.ends_at else None,
            "weekly": w.weekly,
        },
    )


async def _window_reply(db: AsyncSession, w: ChangeWindow, user: User) -> WindowOut:
    project = await db.get(Project, w.project_id) if w.project_id else None
    codes = {w.project_id: project.code} if project else {}
    return await _window_out(w, user, codes, await _lead_projects(db, user))


@router.post("/changes/windows", response_model=WindowOut, status_code=201)
async def create_window(
    body: WindowIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    await _can_manage_window(db, user, body.project_id)
    count = (await db.execute(select(func.count()).select_from(ChangeWindow))).scalar_one()
    if count >= MAX_WINDOWS:
        raise HTTPException(422, "Trop de fenêtres enregistrées")
    w = ChangeWindow(
        project_id=body.project_id,
        kind=body.kind,
        title=body.title.strip(),
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        weekly=body.weekly,
        until=body.until if body.weekly else None,
        notes=_clean(body.notes),
        created_by=user.id,
    )
    db.add(w)
    await db.flush()
    await _window_record(db, user, request, "create", w)
    await db.commit()
    return await _window_reply(db, w, user)


async def _window(db: AsyncSession, window_id: uuid.UUID, user: User) -> ChangeWindow:
    w = await db.get(ChangeWindow, window_id)
    if w is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fenêtre introuvable")
    await _can_manage_window(db, user, w.project_id)
    return w


@router.patch("/changes/windows/{window_id}", response_model=WindowOut)
async def update_window(
    window_id: uuid.UUID,
    body: WindowPatch,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    w = await _window(db, window_id, user)
    if body.version != w.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "La fenêtre a été modifiée entre-temps, rechargez-la")
    for key, value in body.model_dump(exclude_unset=True, exclude={"version"}).items():
        if key in ("title", "kind", "starts_at", "ends_at", "weekly") and value is None:
            continue
        if key == "title":
            value = value.strip()
        if key == "notes":
            value = _clean(value)
        setattr(w, key, value)
    if rules.aware(w.ends_at) <= rules.aware(w.starts_at):
        raise HTTPException(422, "La fin doit venir après le début")
    if not w.weekly:
        w.until = None
    w.version += 1
    await _window_record(db, user, request, "update", w)
    await db.commit()
    return await _window_reply(db, w, user)


@router.delete("/changes/windows/{window_id}", status_code=204)
async def delete_window(
    window_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    w = await _window(db, window_id, user)
    await _window_record(db, user, request, "delete", w, before={"title": w.title})
    await db.delete(w)
    await db.commit()
