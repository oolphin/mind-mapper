"""Bibliothèque de modèles : enregistrer une intervention comme modèle, en créer une depuis un
modèle, et partager les modèles par fichier entre équipes ou installations."""

import json
import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, library, transfer
from ..db import get_db
from ..deps import client_ip, current_user, require
from ..i18n import request_lang
from ..models import Project, Template, User
from ..security import Action
from .transfer import _read_body

router = APIRouter(tags=["modèles"])

Name = Field(min_length=2, max_length=160)
Description = Field(default=None, max_length=2000)


class TemplateSave(BaseModel):
    name: str = Name
    description: str | None = Description
    include_people: bool = False
    include_addressing: bool = True


class TemplatePatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Description


class TemplateUse(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=2, max_length=200)
    window_start: datetime | None = None


def _can_manage(t: Template, user: User) -> bool:
    return user.is_admin or (t.created_by is not None and t.created_by == user.id)


async def _out(db: AsyncSession, rows: list[Template], user: User, lang: str) -> list[dict]:
    authors = {t.created_by for t in rows if t.created_by}
    names = {}
    if authors:
        names = dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(authors)))).all())
    labels = {k.key: k.label_for(lang) for k in (await custom.load(db, "kinds")).items}
    return [
        {
            "id": str(t.id),
            "name": t.name,
            "description": t.description,
            "kind": t.kind,
            "kind_label": labels.get(t.kind or "", t.kind),
            "source_code": t.source_code,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
            "created_by": names.get(t.created_by),
            "can_manage": _can_manage(t, user),
            "has_schedule": any(library.OFFSET in n for n in t.tree.get("nodes", [])),
            **library.stats(t.tree),
        }
        for t in rows
    ]


async def _get(db: AsyncSession, template_id: uuid.UUID) -> Template:
    t = await db.get(Template, template_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle introuvable")
    return t


async def _name_free(db: AsyncSession, name: str, but: uuid.UUID | None = None) -> None:
    q = select(Template.id).where(Template.name == name)
    found = (await db.execute(q)).scalar_one_or_none()
    if found is not None and found != but:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un modèle porte déjà ce nom")


@router.get("/templates")
async def list_templates(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rows = list((await db.execute(select(Template).order_by(Template.name))).scalars())
    return await _out(db, rows, user, request_lang(request))


@router.post("/projects/{project_id}/template", status_code=201)
async def save_as_template(
    project_id: uuid.UUID,
    body: TemplateSave,
    request: Request,
    user: User = Depends(require(Action.edit_structure)),
    db: AsyncSession = Depends(get_db),
):
    """Enregistre l'intervention comme modèle, remise à zéro (tout « à faire », cases décochées)."""
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    name = body.name.strip()
    await _name_free(db, name)
    content = library.from_export(
        await transfer.build(db, project),
        include_people=body.include_people,
        include_addressing=body.include_addressing,
    )
    t = Template(
        name=name,
        description=(body.description or "").strip() or None,
        tree=content,
        kind=project.kind,
        source_code=project.code,
        created_by=user.id,
    )
    db.add(t)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="template_save",
        object_type="project",
        object_id=project.id,
        after={"template": name, **library.stats(content)},
    )
    await db.commit()
    return (await _out(db, [t], user, request_lang(request)))[0]


@router.patch("/templates/{template_id}")
async def update_template(
    template_id: uuid.UUID,
    body: TemplatePatch,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    t = await _get(db, template_id)
    if not _can_manage(t, user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Seuls l'auteur du modèle et les administrateurs peuvent le modifier"
        )
    before = {"name": t.name, "description": t.description}
    if body.name is not None:
        await _name_free(db, body.name.strip(), t.id)
        t.name = body.name.strip()
    if "description" in body.model_fields_set:
        t.description = (body.description or "").strip() or None
    t.version += 1
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="update",
        object_type="template",
        object_id=t.id,
        before=before,
        after={"name": t.name, "description": t.description},
    )
    await db.commit()
    return (await _out(db, [t], user, request_lang(request)))[0]


@router.delete("/templates/{template_id}", status_code=204)
async def delete_template(
    template_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    t = await _get(db, template_id)
    if not _can_manage(t, user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Seuls l'auteur du modèle et les administrateurs peuvent le supprimer"
        )
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="delete",
        object_type="template",
        object_id=t.id,
        before={"name": t.name},
    )
    await db.delete(t)
    await db.commit()


@router.post("/templates/{template_id}/use", status_code=201)
async def use_template(
    template_id: uuid.UUID,
    body: TemplateUse,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Crée une nouvelle intervention à partir du modèle ; la personne devient chef de projet."""
    t = await _get(db, template_id)
    same = (await db.execute(select(Project.deleted_at).where(Project.code == body.code))).first()
    if same is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ce code est déjà pris par une intervention de la corbeille : restaurez-la ou choisissez un autre code"
            if same[0] is not None
            else "Ce code est déjà pris par une autre intervention",
        )
    raw = library.instantiate(t.tree, code=body.code, title=body.title.strip(), window_start=body.window_start)
    try:
        data = transfer.parse(raw)
    except transfer.ImportProblem as exc:
        raise HTTPException(422, {"problems": exc.problems}) from None
    project, summary = await transfer.restore(db, data, user, body.code)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="create",
        object_type="project",
        object_id=project.id,
        after={"code": project.code, "title": project.title, "template": t.name},
    )
    await db.commit()
    return {"id": str(project.id), **summary}


@router.get("/templates/{template_id}/export")
async def export_template(
    template_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Fichier du modèle, à importer sur une autre installation ou à donner à une autre équipe."""
    t = await _get(db, template_id)
    await audit.record(
        db, user_id=user.id, ip=client_ip(request), action="export", object_type="template", object_id=t.id
    )
    await db.commit()
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", t.name).strip("_")[:60] or "modele"
    return JSONResponse(
        library.wrap(t.name, t.description, t.kind or "mixte", t.tree),
        headers={"Content-Disposition": f'attachment; filename="modele-{safe}.json"', "Cache-Control": "no-store"},
    )


@router.post("/templates/import")
async def import_template(
    request: Request,
    check: bool = Query(False, description="Vérifie le fichier sans rien créer"),
    name: str | None = Query(None, min_length=2, max_length=160),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    """Ajoute un modèle à la bibliothèque depuis un fichier de modèle ou un export d'intervention."""
    body = await _read_body(request)
    try:
        raw = json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(422, {"problems": ["le fichier n'est pas un JSON lisible"]}) from None
    try:
        file_name, description, content = library.unwrap(raw)
    except transfer.ImportProblem as exc:
        raise HTTPException(422, {"problems": exc.problems}) from None
    project = content.get("project", {})
    final = (name or file_name or project.get("title") or "").strip()[:160]
    if len(final) < 2:
        final = "Modèle importé"
    taken = (await db.execute(select(Template.id).where(Template.name == final))).scalar_one_or_none() is not None
    result = {"name": final, "name_taken": taken, "description": description, **library.stats(content)}
    if check:
        return result
    if taken:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un modèle porte déjà ce nom")
    kind = project.get("kind") if isinstance(project.get("kind"), str) else "mixte"
    t = Template(
        name=final,
        description=description,
        tree=content,
        kind=kind,
        source_code=project.get("code") if isinstance(project.get("code"), str) else None,
        created_by=user.id,
    )
    db.add(t)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="import",
        object_type="template",
        object_id=t.id,
        after={"name": final, **library.stats(content)},
    )
    await db.commit()
    return JSONResponse((await _out(db, [t], user, request_lang(request)))[0], status_code=201)
