"""Validation de recette d'une tâche, d'une phase ou de toute l'intervention.

Les règles (qui valide, comment la recette avance) sont décrites dans app/acceptance.py.
Toute action passe par le journal d'audit (object_type « acceptance ») et prévient les
personnes concernées par la cloche et, s'ils sont ouverts, par mail, Teams ou webhook.
"""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import acceptance as rules
from .. import audit, notify
from ..db import get_db
from ..deps import admin_bypass, client_ip, project_role, require
from ..models import (
    Acceptance,
    AcceptanceReserve,
    AcceptanceState,
    NodeKind,
    NodeStatus,
    PlanNode,
    Project,
    ProjectRole,
    User,
)
from ..security import Action, is_allowed

router = APIRouter(prefix="/projects", tags=["recette"])

MAX_VALIDATORS = 20
MAX_RESERVES = 100

TEXT = {
    "fr": {
        "requested_title": "Recette à faire : {scope}",
        "requested_body": "{who} demande la recette de « {scope} ».",
        "decided_valide": "Recette validée : {scope}",
        "decided_reserves": "Recette validée avec réserves : {scope}",
        "decided_refuse": "Recette refusée : {scope}",
        "decided_body": "{who} a tranché.",
        "decided_body_comment": "{who} : {comment}",
        "lifted_title": "Réserves levées : {scope}",
        "lifted_body": "{who} a levé la dernière réserve, la recette est validée.",
        "project": "toute l'intervention",
    },
    "en": {
        "requested_title": "Acceptance to review: {scope}",
        "requested_body": "{who} asks for acceptance of “{scope}”.",
        "decided_valide": "Accepted: {scope}",
        "decided_reserves": "Accepted with reservations: {scope}",
        "decided_refuse": "Acceptance refused: {scope}",
        "decided_body": "{who} made the call.",
        "decided_body_comment": "{who}: {comment}",
        "lifted_title": "Reservations lifted: {scope}",
        "lifted_body": "{who} lifted the last reservation, the acceptance is complete.",
        "project": "the whole intervention",
    },
}


def _t(lang: str, key: str, **kw) -> str:
    return TEXT.get(lang, TEXT["fr"])[key].format(**kw)


# --- Schémas ------------------------------------------------------------------------------------


class Person(BaseModel):
    id: uuid.UUID
    name: str


class ReserveOut(BaseModel):
    id: uuid.UUID
    label: str
    severity: str
    due_at: datetime | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    lifted_by: str | None = None
    lifted_at: datetime | None = None
    lift_comment: str | None = None


class HistoryOut(BaseModel):
    at: datetime
    by: str | None = None
    action: str
    state: str | None = None
    round: int = 1
    comment: str | None = None


class AcceptanceOut(BaseModel):
    id: uuid.UUID
    node_id: uuid.UUID | None
    # Ce qu'on recette : titre de la tâche ou de la phase, vide pour l'intervention entière
    scope: str | None
    kind: Literal["projet", "phase", "jalon", "tache"]
    node_status: NodeStatus | None = None
    state: AcceptanceState
    round: int
    requested_by: Person | None = None
    requested_at: datetime | None = None
    request_note: str | None = None
    validators: list[Person] = []
    # Valideurs effectifs quand personne n'est désigné (chefs de projet)
    default_validators: list[Person] = []
    decided_by: Person | None = None
    # Signée par le client depuis le portail : le nom qu'il a saisi
    signed_by_client: str | None = None
    decided_at: datetime | None = None
    decision_comment: str | None = None
    reserves: list[ReserveOut] = []
    reserves_open: int = 0
    history: list[HistoryOut] = []
    can_decide: bool = False
    can_cancel: bool = False
    can_rerequest: bool = False
    can_set_validators: bool = False


class AcceptanceList(BaseModel):
    items: list[AcceptanceOut]
    # Droit de demander une recette (suivi de l'avancement)
    can_request: bool
    # Personnes qu'on peut désigner comme valideurs (comptes avec un rôle sur l'intervention)
    people: list[Person]


class ReserveIn(BaseModel):
    label: str = Field(min_length=1, max_length=300)
    severity: Literal["mineure", "majeure"] = "mineure"
    due_at: datetime | None = None


class RequestIn(BaseModel):
    # Vide : toute l'intervention
    node_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=4000)
    validators: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_VALIDATORS)


class DecisionIn(BaseModel):
    decision: Literal["valide", "reserves", "refuse"]
    comment: str | None = Field(default=None, max_length=4000)
    reserves: list[ReserveIn] = Field(default_factory=list, max_length=MAX_RESERVES)


class ValidatorsIn(BaseModel):
    validators: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_VALIDATORS)


class CommentIn(BaseModel):
    comment: str | None = Field(default=None, max_length=4000)


class ReservePatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=300)
    severity: Literal["mineure", "majeure"] | None = None
    due_at: datetime | None = None
    lifted: bool | None = None
    comment: str | None = Field(default=None, max_length=4000)


# --- Lecture -----------------------------------------------------------------------------------


async def _names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = (await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all()
    return dict(rows)


async def _candidates(db: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """Comptes actifs ayant un rôle sur l'intervention (lecteurs compris : un client peut valider)."""
    people = await rules.project_people(db, project_id)
    if not people:
        return {}
    q = select(User.id, User.display_name).where(
        User.id.in_(people), User.is_active, User.has_login, User.deleted_at.is_(None)
    )
    return dict((await db.execute(q)).all())


async def _out(db: AsyncSession, acc: Acceptance, user: User, can_progress: bool, can_lead: bool) -> AcceptanceOut:
    node = await db.get(PlanNode, acc.node_id) if acc.node_id else None
    chosen = rules.designated(acc)
    defaults = set() if chosen else await rules.deciders(db, acc)
    wanted = chosen | defaults | {acc.requested_by, acc.decided_by}
    wanted |= {r.created_by for r in acc.reserves} | {r.lifted_by for r in acc.reserves}
    wanted |= {uuid.UUID(h["by"]) for h in acc.history or [] if h.get("by")}
    names = await _names(db, {u for u in wanted if u})

    def person(uid: uuid.UUID | None) -> Person | None:
        return Person(id=uid, name=names[uid]) if uid and uid in names else None

    decide = await rules.can_decide(db, acc, user)
    mine = acc.requested_by == user.id
    return AcceptanceOut(
        id=acc.id,
        node_id=acc.node_id,
        scope=node.title if node else None,
        kind=node.kind.value if node else "projet",
        node_status=node.status if node else None,
        state=acc.state,
        round=acc.round,
        requested_by=person(acc.requested_by),
        requested_at=acc.requested_at,
        request_note=acc.request_note,
        validators=[p for p in (person(u) for u in chosen) if p],
        default_validators=sorted((p for p in (person(u) for u in defaults) if p), key=lambda p: p.name.lower()),
        decided_by=person(acc.decided_by),
        signed_by_client=acc.signed_name if acc.decided_by_portal or (acc.signed_name and not acc.decided_by) else None,
        decided_at=acc.decided_at,
        decision_comment=acc.decision_comment,
        reserves=[
            ReserveOut(
                id=r.id,
                label=r.label,
                severity=r.severity,
                due_at=r.due_at,
                created_by=names.get(r.created_by) if r.created_by else None,
                created_at=r.created_at,
                lifted_by=names.get(r.lifted_by) if r.lifted_by else None,
                lifted_at=r.lifted_at,
                lift_comment=r.lift_comment,
            )
            for r in acc.reserves
        ],
        reserves_open=acc.reserves_open,
        history=[
            HistoryOut(
                at=h["at"],
                by=names.get(uuid.UUID(h["by"])) if h.get("by") else h.get("by_name"),
                action=h["action"],
                state=h.get("state"),
                round=h.get("round", 1),
                comment=h.get("comment"),
            )
            for h in acc.history or []
        ],
        can_decide=decide,
        can_cancel=acc.state == AcceptanceState.a_recetter and (mine or can_lead),
        can_rerequest=acc.state == AcceptanceState.refuse and can_progress,
        can_set_validators=acc.state == AcceptanceState.a_recetter and (mine or can_lead),
    )


async def _rights(db: AsyncSession, project_id: uuid.UUID, user: User) -> tuple[bool, bool]:
    role = await project_role(db, project_id, user)
    bypass = admin_bypass(user)
    return (
        is_allowed(role, Action.update_progress, is_admin=bypass),
        bypass or role == ProjectRole.chef_projet,
    )


def _order(acc: Acceptance, order: dict[uuid.UUID, int]) -> tuple:
    return (acc.node_id is not None, order.get(acc.node_id, 0) if acc.node_id else 0)


@router.get("/{project_id}/acceptances", response_model=AcceptanceList)
async def list_acceptances(
    project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    rows = list((await db.execute(select(Acceptance).where(Acceptance.project_id == project_id))).scalars())
    nodes = (
        await db.execute(
            select(PlanNode.id, PlanNode.parent_id, PlanNode.position).where(PlanNode.project_id == project_id)
        )
    ).all()
    order = _tree_order(nodes)
    rows.sort(key=lambda a: _order(a, order))
    can_progress, can_lead = await _rights(db, project_id, user)
    people = await _candidates(db, project_id)
    return AcceptanceList(
        items=[await _out(db, a, user, can_progress, can_lead) for a in rows],
        can_request=can_progress,
        people=sorted((Person(id=k, name=v) for k, v in people.items()), key=lambda p: p.name.lower()),
    )


def _tree_order(rows) -> dict[uuid.UUID, int]:
    """Ordre de lecture de la carte : chaque élément suivi de ses enfants."""
    children: dict = {}
    for nid, parent, pos in rows:
        children.setdefault(parent, []).append((pos, nid))
    out: dict[uuid.UUID, int] = {}
    stack = [nid for _, nid in sorted(children.get(None, []), reverse=True)]
    while stack:
        cur = stack.pop()
        if cur in out:
            continue
        out[cur] = len(out)
        stack.extend(nid for _, nid in sorted(children.get(cur, []), reverse=True))
    return out


# --- Outils communs ----------------------------------------------------------------------------


async def _get(db: AsyncSession, project_id: uuid.UUID, acceptance_id: uuid.UUID) -> Acceptance:
    acc = await db.get(Acceptance, acceptance_id)
    if acc is None or acc.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recette introuvable")
    return acc


async def _check_validators(
    db: AsyncSession, project_id: uuid.UUID, ids: list[uuid.UUID], requester: uuid.UUID | None
) -> list[str]:
    if requester is not None and requester in ids:
        raise HTTPException(422, "Celui qui demande la recette ne peut pas en être le valideur")
    allowed = await _candidates(db, project_id)
    unknown = [i for i in ids if i not in allowed]
    if unknown:
        raise HTTPException(422, "Un valideur doit avoir un compte et un rôle sur l'intervention")
    return list(dict.fromkeys(str(i) for i in ids))


async def _scope_label(db: AsyncSession, acc: Acceptance, lang: str) -> str:
    if acc.node_id:
        node = await db.get(PlanNode, acc.node_id)
        if node is not None:
            return node.title
    return _t(lang, "project")


async def _notify(
    db: AsyncSession,
    outbox: notify.Outbox,
    acc: Acceptance,
    actor: User,
    recipients: set[uuid.UUID],
    title_key: str,
    body_key: str,
    **kw,
) -> None:
    project = await db.get(Project, acc.project_id)
    cfg = await outbox.config(db)
    node = await db.get(PlanNode, acc.node_id) if acc.node_id else None
    labels = {lang: await _scope_label(db, acc, lang) for lang in ("fr", "en")}

    def build(lang: str) -> notify.Message:
        scope = labels.get(lang, labels["fr"])
        return notify.Message(
            event="acceptance",
            title=_t(lang, title_key, scope=scope),
            body=_t(lang, body_key, who=actor.display_name, scope=scope, **kw),
            project_id=str(project.id),
            project_code=project.code,
            project_title=project.title,
            node_id=str(node.id) if node else "",
            node_title=node.title if node else "",
            link=notify.link(cfg, project.id),
        )

    await notify.emit(db, outbox, recipients=recipients, actor_id=actor.id, build=build)


async def _people_to_tell(db: AsyncSession, acc: Acceptance) -> set[uuid.UUID]:
    """Après une décision : le demandeur, les intervenants de la tâche et les chefs de projet."""
    out = {acc.requested_by} if acc.requested_by else set()
    if acc.node_id:
        node = await db.get(PlanNode, acc.node_id)
        if node is not None:
            out |= {a.user_id for a in node.assignees}
    return out | await rules.leads(db, acc.project_id)


async def _record(db, user, request, action: str, acc: Acceptance, before=None, after=None) -> None:
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type="acceptance",
        object_id=acc.id,
        before=before,
        after={"node_id": str(acc.node_id) if acc.node_id else None, "state": acc.state.value, **(after or {})},
    )


async def _done(db: AsyncSession, acc: Acceptance, user: User, background: BackgroundTasks, outbox) -> AcceptanceOut:
    await db.commit()
    background.add_task(outbox.flush)
    await db.refresh(acc)
    can_progress, can_lead = await _rights(db, acc.project_id, user)
    return await _out(db, acc, user, can_progress, can_lead)


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


# --- Demande ----------------------------------------------------------------------------------


@router.post("/{project_id}/acceptances", response_model=AcceptanceOut, status_code=201)
async def request_acceptance(
    project_id: uuid.UUID,
    body: RequestIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.update_progress)),
    db: AsyncSession = Depends(get_db),
):
    """Demande la recette. Après un refus, repart sur la même recette avec un nouveau passage."""
    if body.node_id:
        node = await db.get(PlanNode, body.node_id)
        if node is None or node.project_id != project_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Nœud introuvable")
        if node.kind != NodeKind.phase and node.status != NodeStatus.termine:
            raise HTTPException(status.HTTP_409_CONFLICT, "Une tâche se recette une fois terminée")
        q = select(Acceptance).where(Acceptance.node_id == body.node_id)
    else:
        q = select(Acceptance).where(Acceptance.project_id == project_id, Acceptance.node_id.is_(None))
    acc = (await db.execute(q)).scalar_one_or_none()
    validators = await _check_validators(db, project_id, body.validators, user.id)
    note = _clean(body.note)
    if acc is None:
        acc = Acceptance(project_id=project_id, node_id=body.node_id, round=1, history=[], validators=[])
        db.add(acc)
        action = "request"
    elif acc.state == AcceptanceState.refuse:
        acc.round += 1
        action = "rerequest"
    else:
        raise HTTPException(status.HTTP_409_CONFLICT, "Une recette est déjà en cours ou validée pour cet élément")
    acc.state = AcceptanceState.a_recetter
    acc.requested_by, acc.requested_at, acc.request_note = user.id, rules.now(), note
    acc.validators = validators
    acc.decided_by = acc.decided_at = acc.decision_comment = None
    rules.log(acc, user, action, note)
    await db.flush()
    outbox = notify.Outbox()
    await _notify(db, outbox, acc, user, await rules.deciders(db, acc), "requested_title", "requested_body")
    await _record(db, user, request, action, acc, after={"round": acc.round, "validators": validators})
    return await _done(db, acc, user, background, outbox)


@router.put("/{project_id}/acceptances/{acceptance_id}/validators", response_model=AcceptanceOut)
async def set_validators(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    body: ValidatorsIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get(db, project_id, acceptance_id)
    _, can_lead = await _rights(db, project_id, user)
    if not (can_lead or acc.requested_by == user.id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet choisissent les valideurs"
        )
    if acc.state != AcceptanceState.a_recetter:
        raise HTTPException(status.HTTP_409_CONFLICT, "La recette a déjà été tranchée")
    before = list(acc.validators or [])
    acc.validators = await _check_validators(db, project_id, body.validators, acc.requested_by)
    added = rules.designated(acc) - {uuid.UUID(v) for v in before}
    rules.log(acc, user, "validators")
    outbox = notify.Outbox()
    if added:
        await _notify(db, outbox, acc, user, added, "requested_title", "requested_body")
    await _record(
        db, user, request, "validators", acc, before={"validators": before}, after={"validators": acc.validators}
    )
    return await _done(db, acc, user, background, outbox)


@router.delete("/{project_id}/acceptances/{acceptance_id}", status_code=204)
async def cancel_acceptance(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Retire une demande pas encore tranchée. Une recette tranchée reste au procès-verbal."""
    acc = await _get(db, project_id, acceptance_id)
    _, can_lead = await _rights(db, project_id, user)
    if not (can_lead or acc.requested_by == user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seuls le demandeur et les chefs de projet retirent une demande")
    if acc.state != AcceptanceState.a_recetter:
        raise HTTPException(status.HTTP_409_CONFLICT, "La recette a déjà été tranchée")
    await _record(db, user, request, "cancel", acc, before={"round": acc.round})
    if acc.round > 1:
        # Un passage précédent a été refusé : on revient à ce refus, qui reste au procès-verbal.
        acc.round -= 1
        acc.state = AcceptanceState.refuse
        last = next((h for h in reversed(acc.history or []) if h["action"] == "refuse"), None)
        if last:
            acc.decided_by = uuid.UUID(last["by"]) if last.get("by") else None
            acc.decided_at = datetime.fromisoformat(last["at"])
            acc.decision_comment = last.get("comment")
        rules.log(acc, user, "cancel")
    else:
        await db.delete(acc)
    await db.commit()


# --- Décision ----------------------------------------------------------------------------------


@router.post("/{project_id}/acceptances/{acceptance_id}/decision", response_model=AcceptanceOut)
async def decide(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get(db, project_id, acceptance_id)
    if not await rules.can_decide(db, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous n'êtes pas valideur de cette recette")
    if acc.state != AcceptanceState.a_recetter:
        raise HTTPException(status.HTTP_409_CONFLICT, "La recette a déjà été tranchée")
    comment = _clean(body.comment)
    if body.decision == "refuse" and not comment:
        raise HTTPException(422, "Dites pourquoi la recette est refusée")
    if body.decision == "reserves" and not body.reserves and not acc.reserves_open:
        raise HTTPException(422, "Ajoutez au moins une réserve à lever")
    if body.decision != "reserves" and body.reserves:
        raise HTTPException(422, "Des réserves ne vont qu'avec « validé avec réserves »")
    if len(acc.reserves) + len(body.reserves) > MAX_RESERVES:
        raise HTTPException(422, "Trop de réserves sur cette recette")
    start = len(acc.reserves)
    for i, r in enumerate(body.reserves):
        acc.reserves.append(
            AcceptanceReserve(
                position=start + i,
                label=r.label.strip(),
                severity=r.severity,
                due_at=r.due_at,
                created_by=user.id,
                created_at=rules.now(),
            )
        )
    acc.state = AcceptanceState(body.decision)
    acc.decided_by, acc.decided_at, acc.decision_comment = user.id, rules.now(), comment
    rules.log(acc, user, body.decision, comment, reserves=len(body.reserves) or None)
    await db.flush()
    outbox = notify.Outbox()
    who = await _people_to_tell(db, acc)
    key = "decided_body_comment" if comment else "decided_body"
    await _notify(db, outbox, acc, user, who, f"decided_{body.decision}", key, comment=comment or "")
    await _record(
        db,
        user,
        request,
        body.decision,
        acc,
        after={"round": acc.round, "comment": comment, "reserves": len(body.reserves)},
    )
    return await _done(db, acc, user, background, outbox)


@router.post("/{project_id}/acceptances/{acceptance_id}/reopen", response_model=AcceptanceOut)
async def reopen(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    body: CommentIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Rouvre une recette validée (anomalie découverte après coup) : nouveau passage à faire."""
    acc = await _get(db, project_id, acceptance_id)
    if not await rules.can_decide(db, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous n'êtes pas valideur de cette recette")
    if acc.state not in (AcceptanceState.valide, AcceptanceState.reserves):
        raise HTTPException(status.HTTP_409_CONFLICT, "Seule une recette validée se rouvre")
    comment = _clean(body.comment)
    acc.round += 1
    acc.state = AcceptanceState.a_recetter
    acc.decided_by = acc.decided_at = acc.decision_comment = None
    rules.log(acc, user, "reopen", comment)
    outbox = notify.Outbox()
    await _notify(db, outbox, acc, user, await _people_to_tell(db, acc), "requested_title", "requested_body")
    await _record(db, user, request, "reopen", acc, after={"round": acc.round, "comment": comment})
    return await _done(db, acc, user, background, outbox)


# --- Réserves ----------------------------------------------------------------------------------


@router.post("/{project_id}/acceptances/{acceptance_id}/reserves", response_model=AcceptanceOut, status_code=201)
async def add_reserve(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    body: ReserveIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    acc = await _get(db, project_id, acceptance_id)
    if not await rules.can_decide(db, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous n'êtes pas valideur de cette recette")
    if acc.state not in (AcceptanceState.a_recetter, AcceptanceState.reserves, AcceptanceState.valide):
        raise HTTPException(status.HTTP_409_CONFLICT, "Une recette refusée ne prend pas de réserve")
    if len(acc.reserves) >= MAX_RESERVES:
        raise HTTPException(422, "Trop de réserves sur cette recette")
    acc.reserves.append(
        AcceptanceReserve(
            position=len(acc.reserves),
            label=body.label.strip(),
            severity=body.severity,
            due_at=body.due_at,
            created_by=user.id,
            created_at=rules.now(),
        )
    )
    if acc.state == AcceptanceState.valide:
        # Une réserve ajoutée après coup : la recette devient « validée avec réserves ».
        acc.state = AcceptanceState.reserves
    rules.log(acc, user, "reserve_add", body.label.strip())
    await _record(db, user, request, "reserve_add", acc, after={"label": body.label.strip()})
    return await _done(db, acc, user, background, notify.Outbox())


@router.patch("/{project_id}/acceptances/{acceptance_id}/reserves/{reserve_id}", response_model=AcceptanceOut)
async def patch_reserve(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    reserve_id: uuid.UUID,
    body: ReservePatch,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Modifie une réserve, ou la lève (lifted=true) / la remet (lifted=false)."""
    acc = await _get(db, project_id, acceptance_id)
    if not await rules.can_decide(db, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous n'êtes pas valideur de cette recette")
    res = next((r for r in acc.reserves if r.id == reserve_id), None)
    if res is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Réserve introuvable")
    changes = body.model_dump(exclude_unset=True)
    before = {"label": res.label, "lifted": res.lifted_at is not None}
    for k in ("label", "severity", "due_at"):
        if k in changes and changes[k] is not None:
            setattr(res, k, changes[k].strip() if k == "label" else changes[k])
    if "due_at" in changes and changes["due_at"] is None:
        res.due_at = None
    outbox = notify.Outbox()
    action = "reserve_update"
    if body.lifted is True and res.lifted_at is None:
        res.lifted_by, res.lifted_at, res.lift_comment = user.id, rules.now(), _clean(body.comment)
        action = "reserve_lift"
        rules.log(acc, user, action, res.label)
        if acc.state == AcceptanceState.reserves and acc.reserves_open == 0:
            acc.state = AcceptanceState.valide
            rules.log(acc, user, "reserves_lifted")
            await _notify(db, outbox, acc, user, await _people_to_tell(db, acc), "lifted_title", "lifted_body")
    elif body.lifted is False and res.lifted_at is not None:
        res.lifted_by = res.lifted_at = res.lift_comment = None
        action = "reserve_unlift"
        if acc.state == AcceptanceState.valide:
            acc.state = AcceptanceState.reserves
        rules.log(acc, user, action, res.label)
    await _record(
        db, user, request, action, acc, before=before, after={"label": res.label, "lifted": res.lifted_at is not None}
    )
    return await _done(db, acc, user, background, outbox)


@router.delete("/{project_id}/acceptances/{acceptance_id}/reserves/{reserve_id}", response_model=AcceptanceOut)
async def delete_reserve(
    project_id: uuid.UUID,
    acceptance_id: uuid.UUID,
    reserve_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    """Retire une réserve saisie par erreur. Une réserve levée reste au procès-verbal."""
    acc = await _get(db, project_id, acceptance_id)
    if not await rules.can_decide(db, acc, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Vous n'êtes pas valideur de cette recette")
    res = next((r for r in acc.reserves if r.id == reserve_id), None)
    if res is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Réserve introuvable")
    if res.lifted_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Une réserve levée reste au procès-verbal")
    acc.reserves.remove(res)
    for i, r in enumerate(acc.reserves):
        r.position = i
    if acc.state == AcceptanceState.reserves and acc.reserves_open == 0:
        acc.state = AcceptanceState.valide
    rules.log(acc, user, "reserve_delete", res.label)
    await _record(db, user, request, "reserve_delete", acc, before={"label": res.label})
    return await _done(db, acc, user, background, notify.Outbox())
