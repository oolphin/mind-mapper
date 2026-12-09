"""Modules facultatifs de gestion de projet : Coûts et Portefeuille.

Les deux sont coupés d'origine et réglés par l'administrateur dans Personnalisation. Tant qu'un
module est coupé, ses routes répondent 404, comme si elles n'existaient pas.

Coûts : par défaut seuls les chefs de projet (et l'administrateur) voient les montants ; le réglage
« visible_to » peut les ouvrir à tous les membres. Seuls les chefs de projet les modifient. Les taux
horaires des personnes sont réservés à l'administrateur.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, costs, custom, teams, timesheet
from ..db import get_db
from ..deps import admin_bypass, client_ip, current_user, project_role, require, require_admin
from ..exports.data import progress, to_pct
from ..models import (
    NodeKind,
    NodeStatus,
    PlanNode,
    Project,
    ProjectMember,
    ProjectRole,
    ProjectTeam,
    Team,
    User,
)
from ..security import Action, is_allowed

router = APIRouter(tags=["gestion de projet"])

Amount = Field(default=None, ge=0, le=1_000_000_000)


async def cost_settings(db: AsyncSession) -> custom.CostModule:
    cfg = (await custom.load(db, "modules")).costs
    if not cfg.enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module des coûts désactivé")
    return cfg


def sees_costs(role: ProjectRole | None, user: User, cfg: custom.CostModule) -> bool:
    if user.is_admin:
        # L'administrateur n'arrive ici que sur une intervention qu'il peut ouvrir.
        return True
    if role is None:
        return False
    return role == ProjectRole.chef_projet or cfg.visible_to == "membres"


async def _check_view(db: AsyncSession, project_id: uuid.UUID, user: User) -> custom.CostModule:
    cfg = await cost_settings(db)
    role = await project_role(db, project_id, user)
    if not sees_costs(role, user, cfg):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Les coûts de cette intervention sont réservés aux chefs de projet"
        )
    return cfg


async def rates_of(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, float | None]:
    if not ids:
        return {}
    q = select(User.id, User.cost_rate).where(User.id.in_(ids))
    return {uid: (None if r is None else float(r)) for uid, r in (await db.execute(q)).all()}


async def summary_for(db: AsyncSession, project: Project, cfg: custom.CostModule) -> tuple[costs.Summary, list]:
    nodes = list((await db.execute(select(PlanNode).where(PlanNode.project_id == project.id))).scalars().all())
    spent = await timesheet.spent_by_node(db, [project.id])
    who = {a.user_id for n in nodes for a in n.assignees} | {u for per in spent.values() for u in per}
    rates = await rates_of(db, who)
    budget = None if project.budget is None else float(project.budget)
    return costs.compute(nodes, rates, cfg, budget, spent), nodes


async def block_for(db: AsyncSession, project: Project, user: User, with_nodes: bool = False) -> dict[str, Any] | None:
    """Partie « Coûts » du rapport et des exports, ou None si le module est coupé ou si
    l'utilisateur ne doit pas voir les montants de cette intervention."""
    cfg = (await custom.load(db, "modules")).costs
    if not cfg.enabled:
        return None
    if not sees_costs(await project_role(db, project.id, user), user, cfg):
        return None
    s, nodes = await summary_for(db, project, cfg)
    ids = set(s.people) | set(s.missing_rates)
    names = {}
    if ids:
        names = dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())
    return costs.report_block(nodes, s, cfg, names, with_nodes)


def spent_of(c: costs.NodeCost) -> int | None:
    """Minutes réellement saisies (le temps « supposé » d'une tâche terminée n'en est pas)."""
    if c.hours_assumed or not c.hours_actual:
        return None
    return round(c.hours_actual * 60)


# --- Coûts d'une intervention --------------------------------------------------------------


class CostNode(BaseModel):
    id: uuid.UUID
    cost_planned: float | None
    cost_actual: float | None
    # Temps saisi dans la feuille de temps (toutes personnes), en lecture seule ici
    spent_min: int | None
    fixed_planned: float
    fixed_actual: float
    labour_planned: float
    labour_actual: float
    hours_planned: float
    hours_actual: float
    hours_assumed: bool
    missing_rate: bool
    planned: float
    actual: float
    planned_total: float
    actual_total: float
    forecast_total: float


class CostPerson(BaseModel):
    id: uuid.UUID
    name: str
    rate: float | None
    default_rate: bool
    hours_planned: float
    hours_actual: float
    planned: float
    actual: float


class CostTotals(BaseModel):
    budget: float | None
    planned: float
    actual: float
    forecast: float
    variance: float
    remaining: float | None
    consumed_pct: int | None
    fixed_planned: float
    fixed_actual: float
    labour_planned: float
    labour_actual: float
    state: str


class ProjectCosts(BaseModel):
    currency: str
    can_edit: bool
    warn_pct: int
    default_rate: float | None
    done_counts_planned: bool
    totals: CostTotals
    nodes: list[CostNode]
    people: list[CostPerson]
    missing_rates: list[str]


@router.get("/projects/{project_id}/costs", response_model=ProjectCosts)
async def project_costs(
    project_id: uuid.UUID, user: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    cfg = await _check_view(db, project_id, user)
    project = await db.get(Project, project_id)
    s, nodes = await summary_for(db, project, cfg)
    names = {}
    ids = set(s.people) | set(s.missing_rates)
    if ids:
        names = dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())
    role = await project_role(db, project_id, user)
    people = []
    for p in sorted(s.people.values(), key=lambda p: (-p.planned, names.get(p.user_id, ""))):
        people.append(
            CostPerson(
                id=p.user_id,
                name=names.get(p.user_id, "?"),
                rate=p.rate if p.rate is not None else cfg.default_rate,
                default_rate=p.rate is None,
                hours_planned=round(p.hours_planned, 2),
                hours_actual=round(p.hours_actual, 2),
                planned=costs.money(p.planned),
                actual=costs.money(p.actual),
            )
        )
    return ProjectCosts(
        currency=cfg.currency,
        can_edit=is_allowed(role, Action.edit_structure, is_admin=admin_bypass(user)),
        warn_pct=cfg.warn_pct,
        default_rate=cfg.default_rate,
        done_counts_planned=cfg.done_counts_planned,
        totals=CostTotals(**costs.totals_dict(s, cfg.warn_pct)),
        nodes=[
            CostNode(
                id=n.id,
                cost_planned=None if n.cost_planned is None else float(n.cost_planned),
                cost_actual=None if n.cost_actual is None else float(n.cost_actual),
                spent_min=spent_of(s.nodes[n.id]),
                **costs.node_dict(s.nodes[n.id]),
            )
            for n in nodes
        ],
        people=people,
        missing_rates=[names.get(u, "?") for u in s.missing_rates],
    )


class BudgetIn(BaseModel):
    # null retire le budget
    budget: float | None = Amount


@router.put("/projects/{project_id}/budget", response_model=CostTotals)
async def set_budget(
    project_id: uuid.UUID,
    body: BudgetIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    cfg = await cost_settings(db)
    project = await db.get(Project, project_id)
    before = None if project.budget is None else float(project.budget)
    project.budget = None if body.budget is None else round(body.budget, 2)
    project.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update_budget",
        object_type="project",
        object_id=project.id,
        before={"budget": before},
        after={"budget": project.budget},
    )
    await db.commit()
    s, _ = await summary_for(db, project, cfg)
    return CostTotals(**costs.totals_dict(s, cfg.warn_pct))


class NodeCostIn(BaseModel):
    """Champs absents : inchangés. null : vidés."""

    cost_planned: float | None = Amount
    cost_actual: float | None = Amount


@router.put("/projects/{project_id}/nodes/{node_id}/costs", response_model=CostNode)
async def set_node_costs(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    body: NodeCostIn,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    cfg = await cost_settings(db)
    node = await db.get(PlanNode, node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nœud introuvable")
    fields = body.model_fields_set & {"cost_planned", "cost_actual"}
    before = {f: getattr(node, f) for f in fields}
    for f in fields:
        v = getattr(body, f)
        setattr(node, f, round(v, 2) if isinstance(v, float) else v)
    if fields:
        node.version += 1
        await audit.record(
            db,
            user_id=user.id,
            ip=client_ip(request),
            action="update_costs",
            object_type="node",
            object_id=node.id,
            before={k: (float(v) if isinstance(v, float) else v) for k, v in before.items()},
            after={f: getattr(node, f) for f in fields},
        )
    await db.commit()
    project = await db.get(Project, project_id)
    s, _ = await summary_for(db, project, cfg)
    return CostNode(
        id=node.id,
        cost_planned=node.cost_planned,
        cost_actual=node.cost_actual,
        spent_min=spent_of(s.nodes[node.id]),
        **costs.node_dict(s.nodes[node.id]),
    )


# --- Taux horaires (administrateur) --------------------------------------------------------


class RateOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None
    has_login: bool
    rate: float | None


class RateIn(BaseModel):
    rate: float | None = Field(default=None, ge=0, le=100_000)


@router.get("/admin/rates", response_model=list[RateOut])
async def list_rates(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    q = select(User).where(User.deleted_at.is_(None)).order_by(User.display_name)
    return [
        RateOut(id=u.id, name=u.display_name, email=u.email, has_login=u.has_login, rate=u.cost_rate)
        for u in (await db.execute(q)).scalars()
    ]


@router.put("/admin/rates/{user_id}", response_model=RateOut)
async def set_rate(
    user_id: uuid.UUID,
    body: RateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    u = await db.get(User, user_id)
    if u is None or u.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Compte introuvable")
    before = u.cost_rate
    u.cost_rate = None if body.rate is None else round(body.rate, 2)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="update_rate",
        object_type="user",
        object_id=u.id,
        before={"rate": before},
        after={"rate": u.cost_rate},
    )
    await db.commit()
    return RateOut(id=u.id, name=u.display_name, email=u.email, has_login=u.has_login, rate=u.cost_rate)


# --- Portefeuille -------------------------------------------------------------------------


class PortfolioCosts(BaseModel):
    budget: float | None
    planned: float
    actual: float
    forecast: float
    consumed_pct: int | None
    state: str


class PortfolioItem(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    kind: str
    color: str | None
    state: str
    pct: int
    window_start: datetime | None
    window_end: datetime | None
    tasks: int
    done: int
    late: int
    blocked: int
    next_due: datetime | None
    teams: list[dict[str, Any]]
    leads: list[str]
    health: str
    reasons: list[str]
    costs: PortfolioCosts | None = None


class Portfolio(BaseModel):
    currency: str | None
    items: list[PortfolioItem]
    teams: list[dict[str, Any]]


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def health_of(
    *,
    state: str,
    ratio: float,
    late: int,
    blocked: int,
    window_end: datetime | None,
    cost_state: str | None,
    now: datetime,
    horizon_days: int,
) -> tuple[str, list[str]]:
    """Santé d'un projet : vert, orange ou rouge, avec les raisons (codes stables, traduits par l'interface).

    Rouge : une tâche bloquée, la fin prévue dépassée sans avoir fini, ou le budget dépassé.
    Orange : des tâches en retard, la fin proche avec moins de la moitié du travail fait,
    ou le budget au seuil d'alerte. Un projet terminé est « termine ».
    """
    if state == "termine":
        return "termine", []
    red, orange = [], []
    if blocked:
        red.append("bloque")
    if window_end is not None and window_end < now:
        red.append("fin_depassee")
    if cost_state == "depasse":
        red.append("budget_depasse")
    if late:
        orange.append("retard")
    if window_end is not None and now <= window_end <= now + timedelta(days=horizon_days) and ratio < 0.5:
        orange.append("fin_proche")
    if cost_state == "attention":
        orange.append("budget_alerte")
    if red:
        return "rouge", red + orange
    if orange:
        return "orange", orange
    return "vert", []


@router.get("/portfolio", response_model=Portfolio)
async def portfolio(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    modules = await custom.load(db, "modules")
    if not modules.portfolio.enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Module portefeuille désactivé")
    bypass = admin_bypass(user)
    roles = await teams.project_roles(db, user.id)
    q = select(Project).where(Project.deleted_at.is_(None)).order_by(Project.window_start, Project.code)
    if not bypass:
        q = q.where(Project.id.in_(list(roles)))
    projects = list((await db.execute(q)).scalars())
    pids = [p.id for p in projects]
    if not pids:
        return Portfolio(currency=modules.costs.currency if modules.costs.enabled else None, items=[], teams=[])

    nodes_by: dict[uuid.UUID, list[PlanNode]] = defaultdict(list)
    for n in (await db.execute(select(PlanNode).where(PlanNode.project_id.in_(pids)))).scalars():
        nodes_by[n.project_id].append(n)
    team_rows = (
        await db.execute(
            select(ProjectTeam.project_id, Team.id, Team.name, Team.color)
            .join(Team, Team.id == ProjectTeam.team_id)
            .where(ProjectTeam.project_id.in_(pids))
            .order_by(Team.name)
        )
    ).all()
    teams_by: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    all_teams: dict[uuid.UUID, dict[str, Any]] = {}
    for pid, tid, name, color in team_rows:
        t = {"id": str(tid), "name": name, "color": color}
        teams_by[pid].append(t)
        all_teams[tid] = t
    lead_rows = (
        await db.execute(
            select(ProjectMember.project_id, User.display_name)
            .join(User, User.id == ProjectMember.user_id)
            .where(ProjectMember.project_id.in_(pids), ProjectMember.role == ProjectRole.chef_projet)
            .order_by(User.display_name)
        )
    ).all()
    leads_by: dict[uuid.UUID, list[str]] = defaultdict(list)
    for pid, name in lead_rows:
        leads_by[pid].append(name)

    cost_cfg = modules.costs
    rates: dict[uuid.UUID, float | None] = {}
    spent: dict[uuid.UUID, dict[uuid.UUID, int]] = {}
    if cost_cfg.enabled:
        spent = await timesheet.spent_by_node(db, list(pids))
        who = {a.user_id for ns in nodes_by.values() for n in ns for a in n.assignees}
        rates = await rates_of(db, who | {u for per in spent.values() for u in per})

    now = datetime.now(UTC)
    items = []
    for p in projects:
        nodes = nodes_by.get(p.id, [])
        prog = progress(nodes)
        ids = {n.id for n in nodes}
        roots = [n for n in nodes if n.parent_id not in ids]
        w = sum((r.weight if r.weight is not None and r.weight >= 0 else 1) for r in roots)
        s = sum((r.weight if r.weight is not None and r.weight >= 0 else 1) * prog[r.id][0] for r in roots)
        ratio = s / w if w else 0.0
        has_kids = {n.parent_id for n in nodes}
        work = [n for n in nodes if n.id not in has_kids and n.kind != NodeKind.phase] or nodes
        done = sum(1 for n in work if n.status == NodeStatus.termine)
        late = sum(1 for n in nodes if n.due_at and n.status != NodeStatus.termine and _aware(n.due_at) < now)
        blocked = sum(1 for n in nodes if n.status == NodeStatus.bloque)
        dues = [_aware(n.due_at) for n in nodes if n.due_at and n.status != NodeStatus.termine]
        state = "termine" if nodes and ratio >= 1 else "en_cours" if ratio > 0 else "a_faire"
        if blocked:
            state = "bloque"
        pc = None
        if cost_cfg.enabled and sees_costs(roles.get(p.id), user, cost_cfg):
            cs = costs.compute(nodes, rates, cost_cfg, None if p.budget is None else float(p.budget), spent)
            pc = PortfolioCosts(
                budget=cs.budget,
                planned=costs.money(cs.planned),
                actual=costs.money(cs.actual),
                forecast=costs.money(cs.forecast),
                consumed_pct=cs.consumed_pct,
                state=cs.state(cost_cfg.warn_pct),
            )
        health, reasons = health_of(
            state="termine" if nodes and ratio >= 1 else state,
            ratio=ratio,
            late=late,
            blocked=blocked,
            window_end=_aware(p.window_end),
            cost_state=pc.state if pc else None,
            now=now,
            horizon_days=modules.portfolio.horizon_days,
        )
        items.append(
            PortfolioItem(
                id=p.id,
                code=p.code,
                title=p.title,
                kind=p.kind,
                color=p.color,
                state=state,
                pct=to_pct(ratio),
                window_start=p.window_start,
                window_end=p.window_end,
                tasks=len(work),
                done=done,
                late=late,
                blocked=blocked,
                next_due=min(dues) if dues else None,
                teams=teams_by.get(p.id, []),
                leads=leads_by.get(p.id, []),
                health=health,
                reasons=reasons,
                costs=pc,
            )
        )
    return Portfolio(
        currency=cost_cfg.currency if cost_cfg.enabled else None,
        items=items,
        teams=sorted(all_teams.values(), key=lambda t: t["name"]),
    )
