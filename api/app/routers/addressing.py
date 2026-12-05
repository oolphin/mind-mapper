import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..addressing import Mapping, Subnet, check_mapping
from ..db import get_db
from ..deps import client_ip, require
from ..models import Asset, IpMapping, SubnetPlan, User
from ..schemas import IpStatusPatch, MappingIn, MappingOut
from ..security import Action

router = APIRouter(prefix="/projects/{project_id}/addressing", tags=["addressing"])


async def _rows(db: AsyncSession, project_id: uuid.UUID) -> list[MappingOut]:
    res = await db.execute(
        select(IpMapping, Asset, SubnetPlan)
        .join(Asset, Asset.id == IpMapping.asset_id)
        .join(SubnetPlan, SubnetPlan.id == IpMapping.subnet_plan_id)
        .where(IpMapping.project_id == project_id)
        .order_by(Asset.hostname)
    )
    rows = res.all()
    maps = [
        Mapping(
            a.hostname,
            str(m.old_ip),
            str(m.new_ip),
            Subnet(s.label, str(s.old_cidr), str(s.new_cidr), s.new_gateway and str(s.new_gateway)),
        )
        for m, a, s in rows
    ]
    return [
        MappingOut(
            id=m.id,
            hostname=a.hostname,
            kind=a.kind,
            subnet=s.label,
            old_ip=str(m.old_ip),
            new_ip=str(m.new_ip),
            status=m.status,
            issues=check_mapping(mp, maps),
        )
        for (m, a, s), mp in zip(rows, maps, strict=True)
    ]


@router.get("", response_model=list[MappingOut])
async def list_mappings(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    return await _rows(db, project_id)


@router.post("", response_model=list[MappingOut], status_code=201)
async def add_mapping(
    project_id: uuid.UUID,
    body: MappingIn,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    plan = await db.get(SubnetPlan, body.subnet_plan_id)
    if plan is None or plan.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan d'adressage introuvable")
    others = await _rows(db, project_id)
    candidate = Mapping(
        body.hostname,
        body.old_ip,
        body.new_ip,
        Subnet(plan.label, str(plan.old_cidr), str(plan.new_cidr), plan.new_gateway and str(plan.new_gateway)),
    )
    peers = [Mapping(o.hostname, o.old_ip, o.new_ip, candidate.subnet) for o in others]
    issues = check_mapping(candidate, [*peers, candidate])
    if issues:
        raise HTTPException(422, {"issues": issues})

    asset = Asset(project_id=project_id, hostname=body.hostname.upper(), kind=body.kind)
    db.add(asset)
    await db.flush()
    db.add(
        IpMapping(
            project_id=project_id, asset_id=asset.id, subnet_plan_id=plan.id, old_ip=body.old_ip, new_ip=body.new_ip
        )
    )
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="ip_mapping",
        object_id=asset.id,
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return await _rows(db, project_id)


@router.patch("/{mapping_id}", response_model=list[MappingOut])
async def set_status(
    project_id: uuid.UUID,
    mapping_id: uuid.UUID,
    body: IpStatusPatch,
    request: Request,
    user: User = Depends(require(Action.update_ip_status)),
    db: AsyncSession = Depends(get_db),
):
    m = await db.get(IpMapping, mapping_id)
    if m is None or m.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ligne introuvable")
    before = m.status
    m.status = body.status
    m.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="ip_mapping",
        object_id=m.id,
        before={"status": before},
        after={"status": body.status},
    )
    await db.commit()
    return await _rows(db, project_id)
