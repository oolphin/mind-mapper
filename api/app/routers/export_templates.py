"""Modèles PowerPoint de société : liste pour tous, import et gestion par l'administrateur.

Le fichier est envoyé tel quel dans le corps de la requête (comme l'import de documents),
20 Mo au plus, et contrôlé par exports/templates.inspect avant d'être enregistré.
"""

import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom
from ..db import get_db
from ..deps import client_ip, current_user, require_admin, sudo
from ..exports import templates
from ..models import ExportTemplate, User

public = APIRouter(prefix="/export-templates", tags=["exports"])
router = APIRouter(prefix="/admin/export-templates", tags=["admin"], dependencies=[Depends(sudo)])

MAX_TEMPLATES = 20
MEDIA = "application/vnd.openxmlformats-officedocument.presentationml.template"


class TemplateOut(BaseModel):
    id: uuid.UUID
    name: str
    filename: str
    size: int
    info: dict
    has_thumbnail: bool
    cover_layout: int | None
    content_layout: int | None
    panel: bool
    updated_at: datetime | None


class TemplateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    cover_layout: int | None = Field(default=None, ge=0, le=500)
    content_layout: int | None = Field(default=None, ge=0, le=500)
    # Remettre le choix automatique des dispositions
    auto_layouts: bool = False
    panel: bool | None = None


def _out(t: ExportTemplate) -> TemplateOut:
    return TemplateOut(
        id=t.id,
        name=t.name,
        filename=t.filename,
        size=t.size,
        info=t.info or {},
        has_thumbnail=t.thumbnail is not None,
        cover_layout=t.cover_layout,
        content_layout=t.content_layout,
        panel=t.panel,
        updated_at=t.updated_at,
    )


async def _all(db: AsyncSession) -> list[TemplateOut]:
    rows = (await db.execute(select(ExportTemplate).order_by(ExportTemplate.name))).scalars().all()
    return [_out(t) for t in rows]


async def _get(db: AsyncSession, template_id: uuid.UUID) -> ExportTemplate:
    t = await db.get(ExportTemplate, template_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle PowerPoint introuvable")
    return t


async def _body(request: Request) -> bytes:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > templates.MAX_BYTES:
        raise HTTPException(413, "Modèle trop volumineux (20 Mo au maximum)")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > templates.MAX_BYTES:
            raise HTTPException(413, "Modèle trop volumineux (20 Mo au maximum)")
    if not body:
        raise HTTPException(422, "Fichier vide")
    return bytes(body)


async def _inspect(request: Request, filename: str) -> templates.Inspected:
    data = await _body(request)
    try:
        return await run_in_threadpool(templates.inspect, data, filename)
    except templates.TemplateError as e:
        raise HTTPException(422, str(e)) from None


def _clean_name(filename: str) -> str:
    base = re.sub(r"\.(potx|pptx)$", "", filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1], flags=re.IGNORECASE)
    return re.sub(r"[\x00-\x1f]", "", base).strip()[:80] or "Modèle"


@public.get("", response_model=list[TemplateOut])
async def list_templates(_: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Modèles proposés dans le bouton Exporter."""
    return await _all(db)


@public.get("/{template_id}/thumbnail")
async def thumbnail(template_id: uuid.UUID, _: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    t = await _get(db, template_id)
    if t.thumbnail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pas de miniature dans ce modèle")
    media = "image/png" if t.thumbnail.startswith(b"\x89PNG") else "image/jpeg"
    return Response(t.thumbnail, media_type=media, headers={"Cache-Control": "private, max-age=300"})


@router.post("", response_model=list[TemplateOut], status_code=201)
async def add_template(
    request: Request,
    filename: str = Query(..., max_length=200),
    name: str | None = Query(None, max_length=80),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Importe un modèle .potx ou .pptx (corps de la requête = le fichier)."""
    count = await db.scalar(select(func.count()).select_from(ExportTemplate))
    if count >= MAX_TEMPLATES:
        raise HTTPException(409, "20 modèles au plus : supprimez-en un avant d'en importer un autre")
    got = await _inspect(request, filename)
    t = ExportTemplate(
        name=(name or "").strip()[:80] or _clean_name(filename),
        filename=filename[:200],
        content=got.content,
        size=len(got.content),
        sha256=got.sha256,
        info=got.info,
        thumbnail=got.thumbnail,
        panel=templates.needs_panel(got.info),
        created_by=admin.id,
    )
    db.add(t)
    await db.flush()
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="export_template_add",
        object_type="export_template",
        object_id=t.id,
        after={"name": t.name, "filename": t.filename, "size": t.size, "sha256": t.sha256},
    )
    await db.commit()
    return await _all(db)


@router.put("/{template_id}", response_model=list[TemplateOut])
async def update_template(
    template_id: uuid.UUID,
    body: TemplateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Renomme, choisit les dispositions de la couverture et des pages, ou le panneau clair."""
    t = await _get(db, template_id)
    count = len((t.info or {}).get("layouts", []))
    for value in (body.cover_layout, body.content_layout):
        if value is not None and value >= count:
            raise HTTPException(422, "Cette disposition n'existe pas dans le modèle")
    before = {"name": t.name, "cover": t.cover_layout, "content": t.content_layout, "panel": t.panel}
    if body.name is not None:
        t.name = body.name.strip()[:80] or t.name
    if body.auto_layouts:
        t.cover_layout = t.content_layout = None
    if body.cover_layout is not None:
        t.cover_layout = body.cover_layout
    if body.content_layout is not None:
        t.content_layout = body.content_layout
    if body.panel is not None:
        t.panel = body.panel
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="export_template_update",
        object_type="export_template",
        object_id=t.id,
        before=before,
        after={"name": t.name, "cover": t.cover_layout, "content": t.content_layout, "panel": t.panel},
    )
    await db.commit()
    return await _all(db)


@router.put("/{template_id}/file", response_model=list[TemplateOut])
async def replace_file(
    template_id: uuid.UUID,
    request: Request,
    filename: str = Query(..., max_length=200),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Remplace le fichier (nouvelle version de la charte) en gardant le nom et les réglages."""
    t = await _get(db, template_id)
    got = await _inspect(request, filename)
    before = {"filename": t.filename, "sha256": t.sha256}
    t.filename, t.content, t.size, t.sha256 = filename[:200], got.content, len(got.content), got.sha256
    t.info, t.thumbnail = got.info, got.thumbnail
    count = len(got.info.get("layouts", []))
    if t.cover_layout is not None and t.cover_layout >= count:
        t.cover_layout = None
    if t.content_layout is not None and t.content_layout >= count:
        t.content_layout = None
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="export_template_replace",
        object_type="export_template",
        object_id=t.id,
        before=before,
        after={"filename": t.filename, "size": t.size, "sha256": t.sha256},
    )
    await db.commit()
    return await _all(db)


@router.get("/{template_id}/file")
async def download_file(template_id: uuid.UUID, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Le fichier tel qu'il a été importé."""
    t = await _get(db, template_id)
    safe = re.sub(r"[^A-Za-z0-9._ -]", "_", t.filename) or "modele.potx"
    media = MEDIA if safe.lower().endswith(".potx") else MEDIA.replace("template", "presentation")
    return Response(
        t.content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "no-store"},
    )


@router.delete("/{template_id}", response_model=list[TemplateOut])
async def delete_template(
    template_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    t = await _get(db, template_id)
    # Modèle choisi par défaut : on revient sur le premier thème
    themes = await custom.load(db, "exports")
    if themes.default == f"modele:{t.id}":
        themes.default = themes.items[0].key
        await custom.save(db, "exports", themes)
    await audit.record(
        db,
        user_id=admin.id,
        ip=client_ip(request),
        action="export_template_delete",
        object_type="export_template",
        object_id=t.id,
        before={"name": t.name, "filename": t.filename, "sha256": t.sha256},
    )
    await db.delete(t)
    await db.commit()
    return await _all(db)
