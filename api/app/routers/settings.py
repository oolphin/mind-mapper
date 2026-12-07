"""Personnalisation : lecture publique (nom, couleurs, libellés) et modification par l'administrateur."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom
from ..db import get_db
from ..deps import client_ip, require_admin
from ..models import User

public = APIRouter(prefix="/settings", tags=["settings"])
router = APIRouter(prefix="/admin/settings", tags=["admin"])


class KindLabel(BaseModel):
    key: str
    label: str


class ChecklistLabel(BaseModel):
    key: str
    label: str
    count: int


class PublicSettings(BaseModel):
    branding: custom.Branding
    statuses: custom.Statuses
    theme: custom.Theme
    kinds: list[KindLabel]
    checklists: list[ChecklistLabel]


class AllSettings(BaseModel):
    branding: custom.Branding
    statuses: custom.Statuses
    kinds: custom.Kinds
    checklists: custom.Checklists
    theme: custom.Theme
    customized: list[str]


class SettingsIn(BaseModel):
    branding: custom.Branding | None = None
    statuses: custom.Statuses | None = None
    kinds: custom.Kinds | None = None
    checklists: custom.Checklists | None = None
    theme: custom.Theme | None = None


@public.get("", response_model=PublicSettings)
async def get_public(db: AsyncSession = Depends(get_db)):
    """Lu avant la connexion : nom, logo et couleurs s'affichent dès la page d'accueil."""
    kinds = await custom.load(db, "kinds")
    return PublicSettings(
        branding=await custom.load(db, "branding"),
        statuses=await custom.load(db, "statuses"),
        theme=await custom.load(db, "theme"),
        kinds=[KindLabel(key=k.key, label=k.label) for k in kinds.items],
        checklists=[
            ChecklistLabel(key=c.key, label=c.label, count=len(c.items))
            for c in (await custom.load(db, "checklists")).items
        ],
    )


async def _all(db: AsyncSession) -> AllSettings:
    return AllSettings(
        branding=await custom.load(db, "branding"),
        statuses=await custom.load(db, "statuses"),
        kinds=await custom.load(db, "kinds"),
        checklists=await custom.load(db, "checklists"),
        theme=await custom.load(db, "theme"),
        customized=sorted(await custom.customized(db)),
    )


@router.get("", response_model=AllSettings)
async def get_all(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    return await _all(db)


@router.put("", response_model=AllSettings)
async def update(
    body: SettingsIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    changed = {}
    for section in custom.SECTIONS:
        value = getattr(body, section)
        if value is not None:
            await custom.save(db, section, value)
            changed[section] = "logo modifié" if section == "branding" and value.logo else True
    await audit.record(
        db, user_id=admin.id, ip=client_ip(request), action="settings", object_type="server", after=changed
    )
    await db.commit()
    return await _all(db)


@router.delete("/{section}", response_model=AllSettings)
async def restore(
    section: str, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    if section not in custom.SECTIONS:
        raise HTTPException(404, "Rubrique inconnue")
    await custom.reset(db, section)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="settings_reset",
        object_type="server",
        after={"section": section},
    )
    await db.commit()
    return await _all(db)
