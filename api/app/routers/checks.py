"""Vérifications automatiques rattachées aux check-lists, et test ponctuel d'une adresse.

Régler une vérification modifie la structure de la check-list : réservé à qui peut modifier la carte.
La lancer relève du suivi de l'intervention, comme mettre à jour la supervision : technicien ou
chef de projet. Un lecteur ne lance rien.
"""

import asyncio
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, checks, custom
from ..checks import CheckConfig
from ..db import get_db
from ..deps import client_ip, require
from ..middleware import RateLimiter
from ..models import ChecklistItem, PlanNode, SubnetPlan, User
from ..schemas import NodeOut
from ..security import Action
from .projects import _node

router = APIRouter(prefix="/projects", tags=["checks"])
limiter = RateLimiter()


class CheckResult(BaseModel):
    ok: bool
    detail: str
    ms: int | None = None
    address: str | None = None


async def _context(db: AsyncSession, project_id: uuid.UUID, user: User, count: int = 1):
    """Réglages, réseaux joignables pour cette intervention, et contrôle du débit de la personne."""
    cfg = await custom.load(db, "checks")
    if not cfg.enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Les vérifications automatiques sont désactivées")
    for _ in range(count):
        wait = limiter.allow(str(user.id), cfg.per_minute)
        if wait:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Trop de vérifications, réessayez dans une minute.",
                headers={"Retry-After": str(int(wait) + 1)},
            )
    nets = list(cfg.extra_networks)
    if cfg.project_networks:
        rows = await db.execute(
            select(SubnetPlan.old_cidr, SubnetPlan.new_cidr).where(SubnetPlan.project_id == project_id)
        )
        project_nets = checks.networks([str(c) for row in rows for c in row if c])
        # Un chef de projet écrit son plan d'adressage : un réseau trop large (10.0.0.0/8, 0.0.0.0/1…)
        # y ouvrirait tout le réseau, voire Internet. Ces réseaux-là ne comptent pas pour les vérifications ;
        # l'administrateur peut toujours les ajouter lui-même dans les réglages.
        minimum = {4: cfg.min_prefix_v4, 6: cfg.min_prefix_v6}
        return cfg, checks.networks(nets) + [n for n in project_nets if checks.narrow_enough(n, minimum)]
    return cfg, checks.networks(nets)


def _config(item: ChecklistItem) -> CheckConfig:
    return CheckConfig(kind=item.check_kind, target=item.check_target, port=item.check_port, expect=item.check_expect)


async def _record(db, request, user, item: ChecklistItem, res: checks.Result) -> None:
    item.check_ok = res.ok
    item.check_at = datetime.now(UTC)
    item.check_detail = res.detail[:300]
    if res.ok and not item.is_done:
        item.is_done, item.done_by, item.done_at = True, user.id, item.check_at
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="auto_check",
        object_type="checklist_item",
        object_id=item.id,
        after={
            "kind": item.check_kind,
            "target": item.check_target,
            "port": item.check_port,
            "address": res.address,
            "ok": res.ok,
            "detail": item.check_detail,
        },
    )


async def _item(db: AsyncSession, project_id: uuid.UUID, item_id: uuid.UUID) -> tuple[ChecklistItem, PlanNode]:
    item = await db.get(ChecklistItem, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Élément introuvable")
    return item, await _node(db, project_id, item.node_id)


async def _back(db: AsyncSession, node: PlanNode) -> PlanNode:
    await db.commit()
    await db.refresh(node, ["checklist", "assignees", "assignment", "version"])
    return node


@router.put("/{project_id}/checklist/{item_id}/check", response_model=NodeOut)
async def set_check(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    body: CheckConfig,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Rattache (ou remplace) la vérification d'un élément. Le dernier résultat est effacé."""
    item, node = await _item(db, project_id, item_id)
    before = item.check and {k: item.check[k] for k in ("kind", "target", "port", "expect")}
    item.check_kind, item.check_target, item.check_port, item.check_expect = (
        body.kind,
        body.target,
        body.port,
        body.expect,
    )
    item.check_ok = item.check_at = item.check_detail = None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="check_set",
        object_type="checklist_item",
        object_id=item.id,
        before=before,
        after=body.model_dump(),
    )
    node.version += 1
    return await _back(db, node)


@router.delete("/{project_id}/checklist/{item_id}/check", response_model=NodeOut)
async def drop_check(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    item, node = await _item(db, project_id, item_id)
    if item.check_kind:
        await audit.record(
            db,
            user_id=user.id,
            ip=client_ip(request),
            action="check_remove",
            object_type="checklist_item",
            object_id=item.id,
            before={"kind": item.check_kind, "target": item.check_target, "port": item.check_port},
        )
    item.check_kind = item.check_target = item.check_port = item.check_expect = None
    item.check_ok = item.check_at = item.check_detail = None
    node.version += 1
    return await _back(db, node)


@router.post("/{project_id}/checklist/{item_id}/check/run", response_model=NodeOut)
async def run_check(
    project_id: uuid.UUID,
    item_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.update_monitoring)),
    db: AsyncSession = Depends(get_db),
):
    """Lance la vérification de l'élément. Au vert, l'élément est coché ; au rouge, il n'est pas décoché."""
    item, node = await _item(db, project_id, item_id)
    if not item.check_kind:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucune vérification sur cet élément")
    cfg, nets = await _context(db, project_id, user)
    res = await checks.run(_config(item), nets, cfg.timeout)
    await _record(db, request, user, item, res)
    return await _back(db, node)


@router.post("/{project_id}/nodes/{node_id}/checks/run", response_model=NodeOut)
async def run_node_checks(
    project_id: uuid.UUID,
    node_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.update_monitoring)),
    db: AsyncSession = Depends(get_db),
):
    """Lance en parallèle toutes les vérifications de la tâche qui ne sont pas encore au vert."""
    node = await _node(db, project_id, node_id)
    todo = [c for c in node.checklist if c.check_kind and not (c.is_done and c.check_ok)]
    if not todo:
        return node
    cfg, nets = await _context(db, project_id, user, len(todo))
    results = await asyncio.gather(*(checks.run(_config(c), nets, cfg.timeout) for c in todo))
    for item, res in zip(todo, results, strict=True):
        await _record(db, request, user, item, res)
    return await _back(db, node)


@router.post("/{project_id}/checks/try", response_model=CheckResult)
async def try_check(
    project_id: uuid.UUID,
    body: CheckConfig,
    request: Request,
    user: User = Depends(require(Action.update_monitoring)),
    db: AsyncSession = Depends(get_db),
):
    """Test ponctuel, sans rien enregistrer d'autre que la ligne du journal : bouton « Tester »
    du réglage d'une vérification et du plan d'adressage."""
    cfg, nets = await _context(db, project_id, user)
    res = await checks.run(body, nets, cfg.timeout)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="auto_check",
        object_type="project",
        object_id=project_id,
        after={**body.model_dump(), "address": res.address, "ok": res.ok, "detail": res.detail[:300]},
    )
    await db.commit()
    return CheckResult(ok=res.ok, detail=res.detail, ms=res.ms, address=res.address)
