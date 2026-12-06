"""Plan d'adressage : plans (sous-réseaux, VLAN, passerelle), équipements et import CSV."""

import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit
from ..addressing import Mapping, Subnet, check_mapping, overlapping_plans, plan_problems
from ..db import get_db
from ..deps import client_ip, require
from ..models import Asset, AssetKind, IpMapping, SubnetPlan, User
from ..schemas import CsvImport, IpStatusPatch, MappingIn, MappingOut, PlanIn, PlanOut
from ..security import Action

router = APIRouter(prefix="/projects/{project_id}/addressing", tags=["addressing"])


def _subnet(s: SubnetPlan) -> Subnet:
    return Subnet(s.label, s.old_cidr and str(s.old_cidr), str(s.new_cidr), s.new_gateway and str(s.new_gateway))


async def _rows(db: AsyncSession, project_id: uuid.UUID) -> list[MappingOut]:
    res = await db.execute(
        select(IpMapping, Asset, SubnetPlan)
        .join(Asset, Asset.id == IpMapping.asset_id)
        .join(SubnetPlan, SubnetPlan.id == IpMapping.subnet_plan_id)
        .where(IpMapping.project_id == project_id)
        .order_by(Asset.hostname)
    )
    rows = res.all()
    maps = [Mapping(a.hostname, str(m.old_ip or ""), str(m.new_ip), _subnet(s)) for m, a, s in rows]
    return [
        MappingOut(
            id=m.id,
            hostname=a.hostname,
            kind=a.kind,
            subnet=s.label,
            subnet_plan_id=s.id,
            old_ip=str(m.old_ip or ""),
            new_ip=str(m.new_ip),
            status=m.status,
            issues=check_mapping(mp, maps),
        )
        for (m, a, s), mp in zip(rows, maps, strict=True)
    ]


async def _plans(db: AsyncSession, project_id: uuid.UUID) -> list[SubnetPlan]:
    q = select(SubnetPlan).where(SubnetPlan.project_id == project_id).order_by(SubnetPlan.label)
    return list((await db.execute(q)).scalars().all())


async def _plan(db: AsyncSession, project_id: uuid.UUID, plan_id: uuid.UUID) -> SubnetPlan:
    plan = await db.get(SubnetPlan, plan_id)
    if plan is None or plan.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan d'adressage introuvable")
    return plan


async def _plans_out(db: AsyncSession, project_id: uuid.UUID) -> list[PlanOut]:
    plans = await _plans(db, project_id)
    counts = dict(
        (
            await db.execute(
                select(IpMapping.subnet_plan_id, func.count())
                .where(IpMapping.project_id == project_id)
                .group_by(IpMapping.subnet_plan_id)
            )
        ).all()
    )
    pairs = overlapping_plans([_subnet(p) for p in plans])
    return [
        PlanOut(
            id=p.id,
            label=p.label,
            old_cidr=p.old_cidr and str(p.old_cidr),
            new_cidr=str(p.new_cidr),
            old_vlan=p.old_vlan,
            new_vlan=p.new_vlan,
            new_gateway=p.new_gateway and str(p.new_gateway),
            equipments=counts.get(p.id, 0),
            overlaps=[b if a == p.label else a for a, b in pairs if p.label in (a, b)],
        )
        for p in plans
    ]


def _clean_plan(body: PlanIn) -> dict:
    data = body.model_dump()
    for k in ("old_cidr", "new_cidr", "new_gateway"):
        data[k] = (data[k] or "").strip() or None
    problems = plan_problems(data["old_cidr"], data["new_cidr"] or "", data["new_gateway"])
    if problems:
        raise HTTPException(422, {"problems": problems})
    data["label"] = data["label"].strip()
    return data


# --- Plans ------------------------------------------------------------------------------


@router.get("/plans", response_model=list[PlanOut])
async def list_plans(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    return await _plans_out(db, project_id)


@router.post("/plans", response_model=list[PlanOut], status_code=201)
async def add_plan(
    project_id: uuid.UUID,
    body: PlanIn,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    data = _clean_plan(body)
    if any(p.label.lower() == data["label"].lower() for p in await _plans(db, project_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Un plan s'appelle déjà « {data['label']} »")
    plan = SubnetPlan(project_id=project_id, **data)
    db.add(plan)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="subnet_plan",
        object_id=plan.id,
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return await _plans_out(db, project_id)


@router.put("/plans/{plan_id}", response_model=list[PlanOut])
async def update_plan(
    project_id: uuid.UUID,
    plan_id: uuid.UUID,
    body: PlanIn,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    plan = await _plan(db, project_id, plan_id)
    data = _clean_plan(body)
    if any(p.id != plan.id and p.label.lower() == data["label"].lower() for p in await _plans(db, project_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Un plan s'appelle déjà « {data['label']} »")
    before = {k: str(getattr(plan, k)) for k in data}
    for k, v in data.items():
        setattr(plan, k, v)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="subnet_plan",
        object_id=plan.id,
        before=before,
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return await _plans_out(db, project_id)


@router.delete("/plans/{plan_id}", response_model=list[PlanOut])
async def delete_plan(
    project_id: uuid.UUID,
    plan_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    plan = await _plan(db, project_id, plan_id)
    used = (
        await db.execute(select(func.count()).select_from(IpMapping).where(IpMapping.subnet_plan_id == plan.id))
    ).scalar_one()
    if used:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Le plan « {plan.label} » contient encore {used} équipement(s) : supprimez-les ou déplacez-les d'abord",
        )
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="subnet_plan",
        object_id=plan.id,
        before={"label": plan.label, "new_cidr": str(plan.new_cidr)},
    )
    await db.delete(plan)
    await db.commit()
    return await _plans_out(db, project_id)


# --- Équipements ------------------------------------------------------------------------


@router.get("", response_model=list[MappingOut])
async def list_mappings(
    project_id: uuid.UUID, _: User = Depends(require(Action.view)), db: AsyncSession = Depends(get_db)
):
    return await _rows(db, project_id)


async def _check(
    db: AsyncSession, project_id: uuid.UUID, body: MappingIn, plan: SubnetPlan, exclude: uuid.UUID | None = None
) -> list[str]:
    others = [o for o in await _rows(db, project_id) if o.id != exclude]
    candidate = Mapping(body.hostname.upper(), body.old_ip.strip(), body.new_ip.strip(), _subnet(plan))
    peers = [Mapping(o.hostname, o.old_ip, o.new_ip, candidate.subnet) for o in others]
    return check_mapping(candidate, [*peers, candidate])


@router.post("", response_model=list[MappingOut], status_code=201)
async def add_mapping(
    project_id: uuid.UUID,
    body: MappingIn,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    plan = await _plan(db, project_id, body.subnet_plan_id)
    issues = await _check(db, project_id, body, plan)
    if issues:
        raise HTTPException(422, {"issues": issues})
    await _create(db, project_id, body, plan)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="ip_mapping",
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return await _rows(db, project_id)


async def _create(db: AsyncSession, project_id: uuid.UUID, body: MappingIn, plan: SubnetPlan) -> None:
    asset = Asset(project_id=project_id, hostname=body.hostname.strip().upper(), kind=body.kind)
    db.add(asset)
    await db.flush()
    db.add(
        IpMapping(
            project_id=project_id,
            asset_id=asset.id,
            subnet_plan_id=plan.id,
            old_ip=body.old_ip.strip() or None,
            new_ip=body.new_ip.strip(),
        )
    )


async def _mapping(db: AsyncSession, project_id: uuid.UUID, mapping_id: uuid.UUID) -> IpMapping:
    m = await db.get(IpMapping, mapping_id)
    if m is None or m.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ligne introuvable")
    return m


@router.put("/{mapping_id}", response_model=list[MappingOut])
async def update_mapping(
    project_id: uuid.UUID,
    mapping_id: uuid.UUID,
    body: MappingIn,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    m = await _mapping(db, project_id, mapping_id)
    plan = await _plan(db, project_id, body.subnet_plan_id)
    issues = await _check(db, project_id, body, plan, exclude=m.id)
    if issues:
        raise HTTPException(422, {"issues": issues})
    asset = await db.get(Asset, m.asset_id)
    before = {"hostname": asset.hostname, "old_ip": str(m.old_ip or ""), "new_ip": str(m.new_ip)}
    asset.hostname, asset.kind = body.hostname.strip().upper(), body.kind
    m.subnet_plan_id, m.old_ip, m.new_ip = plan.id, body.old_ip.strip() or None, body.new_ip.strip()
    m.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="ip_mapping",
        object_id=m.id,
        before=before,
        after=body.model_dump(mode="json"),
    )
    await db.commit()
    return await _rows(db, project_id)


@router.delete("/{mapping_id}", response_model=list[MappingOut])
async def delete_mapping(
    project_id: uuid.UUID,
    mapping_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    m = await _mapping(db, project_id, mapping_id)
    asset = await db.get(Asset, m.asset_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="ip_mapping",
        object_id=m.id,
        before={"hostname": asset.hostname, "new_ip": str(m.new_ip)},
    )
    await db.execute(delete(IpMapping).where(IpMapping.id == m.id))
    await db.execute(delete(Asset).where(Asset.id == asset.id))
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
    m = await _mapping(db, project_id, mapping_id)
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


# --- Import CSV -------------------------------------------------------------------------

COLUMNS = {
    "hostname": {"equipement", "équipement", "hostname", "nom", "machine"},
    "kind": {"type", "kind"},
    "plan": {"plan", "sous-reseau", "sous-réseau", "subnet", "reseau", "réseau"},
    "old_ip": {"ancienne_ip", "ancienne ip", "old_ip", "ip actuelle", "ip_actuelle"},
    "new_ip": {"nouvelle_ip", "nouvelle ip", "new_ip", "ip cible", "ip_cible"},
}
KINDS = {k.value for k in AssetKind}


class _Semicolon(csv.excel):
    delimiter = ";"


@router.post("/import", response_model=list[MappingOut], status_code=201)
async def import_csv(
    project_id: uuid.UUID,
    body: CsvImport,
    request: Request,
    user: User = Depends(require(Action.edit_addressing)),
    db: AsyncSession = Depends(get_db),
):
    """Tout ou rien : si une seule ligne pose problème, rien n'est enregistré et chaque erreur est listée."""
    text = body.csv.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text.split("\n", 1)[0], delimiters=";,\t")
    except csv.Error:
        dialect = _Semicolon
    reader = csv.reader(io.StringIO(text), dialect)
    header = [h.strip().lower() for h in next(reader, [])]
    index = {}
    for field, names in COLUMNS.items():
        for i, h in enumerate(header):
            if h in names:
                index[field] = i
    missing = [f for f in ("hostname", "plan", "new_ip") if f not in index]
    if missing:
        raise HTTPException(
            422,
            {
                "problems": [
                    "en-tête attendu : equipement;type;plan;ancienne_ip;nouvelle_ip (type et ancienne_ip facultatifs)"
                ]
            },
        )
    plans = {p.label.lower(): p for p in await _plans(db, project_id)}
    existing = await _rows(db, project_id)
    accepted: list[tuple[MappingIn, SubnetPlan]] = []
    problems: list[str] = []
    for n, row in enumerate(reader, start=2):
        if not any(c.strip() for c in row):
            continue

        def col(field: str, row=row) -> str:
            i = index.get(field)
            return row[i].strip() if i is not None and i < len(row) else ""

        plan = plans.get(col("plan").lower())
        if plan is None:
            problems.append(f"ligne {n} : plan « {col('plan')} » inconnu, créez-le d'abord")
            continue
        kind = col("kind").lower().replace(" ", "_")
        try:
            item = MappingIn(
                hostname=col("hostname"),
                kind=kind if kind in KINDS else AssetKind.autre,
                subnet_plan_id=plan.id,
                old_ip=col("old_ip"),
                new_ip=col("new_ip"),
            )
        except ValueError:
            problems.append(f"ligne {n} : nom d'équipement ou adresse manquant")
            continue
        candidate = Mapping(item.hostname.upper(), item.old_ip, item.new_ip, _subnet(plan))
        peers = [Mapping(o.hostname, o.old_ip, o.new_ip, candidate.subnet) for o in existing]
        peers += [Mapping(a.hostname.upper(), a.old_ip, a.new_ip, candidate.subnet) for a, _ in accepted]
        issues = check_mapping(candidate, [*peers, candidate])
        if issues:
            problems.append(f"ligne {n} ({item.hostname}) : " + ", ".join(issues))
        else:
            accepted.append((item, plan))
        if len(problems) >= 50:
            problems.append("… import arrêté après 50 erreurs")
            break
    if problems:
        raise HTTPException(422, {"problems": problems})
    if not accepted:
        raise HTTPException(422, {"problems": ["aucune ligne à importer"]})
    for item, plan in accepted:
        await _create(db, project_id, item, plan)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="import",
        object_type="ip_mapping",
        after={"lines": len(accepted)},
    )
    await db.commit()
    return await _rows(db, project_id)
