"""Personnalisation : lecture publique (nom, couleurs, libellés) et modification par l'administrateur."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom
from ..db import get_db
from ..deps import client_ip, require_admin, sudo
from ..i18n import request_lang
from ..models import User
from ..radius import settings as rsettings
from ..sso import settings as sso_settings

public = APIRouter(prefix="/settings", tags=["settings"])
router = APIRouter(prefix="/admin/settings", tags=["admin"], dependencies=[Depends(sudo)])


class KindLabel(BaseModel):
    key: str
    label: str


class ChecklistLabel(BaseModel):
    key: str
    label: str
    count: int


class PublicModules(BaseModel):
    """Ce que l'interface doit savoir des modules : actifs ou non, et la devise. Le taux par défaut
    n'en fait pas partie."""

    costs: bool = False
    portfolio: bool = False
    currency: str = "EUR"
    # Qui voit les montants (chefs, membres) : l'interface n'affiche l'onglet Coûts qu'à eux
    costs_visible_to: str = "chefs"


class SsoButton(BaseModel):
    id: str
    label: str
    kind: str
    domains: list[str] = []


class PublicSettings(BaseModel):
    branding: custom.Branding
    statuses: custom.Statuses
    theme: custom.Theme
    colors: custom.Colors = custom.Colors()
    kinds: list[KindLabel]
    checklists: list[ChecklistLabel]
    trash_days: int
    checks_enabled: bool = True
    map: custom.MapMove = custom.MapMove()
    exports: custom.ExportThemes = custom.ExportThemes()
    # Comptes du domaine (RADIUS) actifs : l'écran de connexion l'indique, avec les domaines
    radius_domains: list[str] | None = None
    modules: PublicModules = PublicModules()
    # Fournisseurs SSO actifs : un bouton chacun sur l'écran de connexion
    sso: list[SsoButton] = []
    sso_first: bool = False
    # Bouton « Se connecter avec une clé d'accès » sur l'écran de connexion
    passkeys: bool = True


class AllSettings(BaseModel):
    branding: custom.Branding
    statuses: custom.Statuses
    kinds: custom.Kinds
    checklists: custom.Checklists
    theme: custom.Theme
    colors: custom.Colors
    trash: custom.Trash
    checks: custom.Checks
    map: custom.MapMove
    exports: custom.ExportThemes
    modules: custom.Modules
    changes: custom.ChangePolicy = custom.ChangePolicy()
    customized: list[str]


class SettingsIn(BaseModel):
    branding: custom.Branding | None = None
    statuses: custom.Statuses | None = None
    kinds: custom.Kinds | None = None
    checklists: custom.Checklists | None = None
    theme: custom.Theme | None = None
    colors: custom.Colors | None = None
    trash: custom.Trash | None = None
    checks: custom.Checks | None = None
    map: custom.MapMove | None = None
    exports: custom.ExportThemes | None = None
    modules: custom.Modules | None = None
    changes: custom.ChangePolicy | None = None


@public.get("", response_model=PublicSettings)
async def get_public(request: Request, db: AsyncSession = Depends(get_db)):
    """Lu avant la connexion : nom, logo et couleurs s'affichent dès la page d'accueil.

    Les libellés sont rendus dans la langue demandée (Accept-Language) quand une variante existe.
    """
    lang = request_lang(request)
    radius = await rsettings.load(db)
    sso_cfg = await sso_settings.load(db)
    kinds = await custom.load(db, "kinds")
    statuses = await custom.load(db, "statuses")
    modules = await custom.load(db, "modules")
    if lang == "en":
        for style in (statuses.a_faire, statuses.en_cours, statuses.termine, statuses.bloque):
            style.label = style.label_en or style.label
    return PublicSettings(
        branding=await custom.load(db, "branding"),
        statuses=statuses,
        theme=await custom.load(db, "theme"),
        colors=await custom.load(db, "colors"),
        kinds=[KindLabel(key=k.key, label=k.label_for(lang)) for k in kinds.items],
        checklists=[
            ChecklistLabel(key=c.key, label=c.label_for(lang), count=len(c.items_for(lang)))
            for c in (await custom.load(db, "checklists")).items
        ],
        trash_days=(await custom.load(db, "trash")).days,
        checks_enabled=(await custom.load(db, "checks")).enabled,
        map=await custom.load(db, "map"),
        exports=await custom.load(db, "exports"),
        radius_domains=radius.domains if radius.enabled else None,
        modules=PublicModules(
            costs=modules.costs.enabled,
            portfolio=modules.portfolio.enabled,
            currency=modules.costs.currency,
            costs_visible_to=modules.costs.visible_to,
        ),
        sso=[SsoButton(id=p.id, label=p.label, kind=p.kind, domains=p.domains) for p in sso_cfg.providers if p.enabled],
        sso_first=sso_cfg.sso_first and any(p.enabled for p in sso_cfg.providers),
        passkeys=(await custom.load(db, "account_security")).passkeys,
    )


async def _all(db: AsyncSession) -> AllSettings:
    return AllSettings(
        branding=await custom.load(db, "branding"),
        statuses=await custom.load(db, "statuses"),
        kinds=await custom.load(db, "kinds"),
        checklists=await custom.load(db, "checklists"),
        theme=await custom.load(db, "theme"),
        colors=await custom.load(db, "colors"),
        trash=await custom.load(db, "trash"),
        checks=await custom.load(db, "checks"),
        map=await custom.load(db, "map"),
        exports=await custom.load(db, "exports"),
        modules=await custom.load(db, "modules"),
        changes=await custom.load(db, "changes"),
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
        # Politique des comptes, verrouillage et journaux ont leurs propres routes, avec ressaisie.
        if section in custom.GUARDED:
            continue
        value = getattr(body, section, None)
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
    if section not in custom.SECTIONS or section in custom.GUARDED:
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
