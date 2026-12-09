"""Livrables documentaires : modèles gérés par l'administrateur, documents de chaque intervention.

Modèles (/doc-templates) : tout le monde les lit, l'administrateur les écrit. Les modèles
d'origine se modifient et se rétablissent, ils ne se suppriment pas.

Livrables d'une intervention (/projects/{id}/docs) : le chef de projet les crée depuis un
modèle, retouche le texte pour l'intervention et les livre. Chaque livraison fige le document
rendu (revision) : on retélécharge exactement ce qui a été remis.
"""

import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import audit, custom, report
from ..db import get_db
from ..deliverables import LABELS, out_docx, out_pdf
from ..deliverables.builtin import BUILTIN, KIND_LABEL, KINDS
from ..deliverables.context import FIELDS, gather, tr
from ..deliverables.context import fmt as fmt_date
from ..deliverables.render import MAX_BODY, render
from ..deps import client_ip, current_user, project_role, require, require_admin
from ..exports import choice
from ..i18n import request_lang
from ..models import ChangeRequest, DocTemplate, Project, ProjectDoc, ProjectDocRevision, User
from ..security import Action, is_allowed
from ..teams import admin_bypass

router = APIRouter(tags=["livrables"])

Kind = Literal["dat", "dex", "retour_arriere", "rfc", "autre"]
DocStatus = Literal["brouillon", "relecture", "valide", "livre"]
Fmt = Literal["pdf", "docx"]
MAX_TEMPLATES = 200
MAX_DOCS = 200
MAX_REVISIONS = 100
MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


# --- Schémas ------------------------------------------------------------------------------------


class TemplateOut(BaseModel):
    id: uuid.UUID
    version: int
    kind: str
    kind_label: str
    name: str
    lang: str
    description: str | None = None
    body: str
    builtin: str | None = None
    # Texte modifié par rapport à l'origine (modèle d'origine seulement)
    modified: bool = False


class TemplateIn(BaseModel):
    kind: Kind = "autre"
    name: str = Field(min_length=1, max_length=120)
    lang: Literal["fr", "en"] = "fr"
    description: str | None = Field(default=None, max_length=300)
    body: str = Field(min_length=1, max_length=MAX_BODY)


class TemplatePatch(BaseModel):
    version: int
    kind: Kind | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    lang: Literal["fr", "en"] | None = None
    description: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, min_length=1, max_length=MAX_BODY)


class FieldOut(BaseModel):
    key: str
    kind: str
    label: str


class PreviewIn(BaseModel):
    body: str = Field(max_length=MAX_BODY)
    project_id: uuid.UUID
    change_id: uuid.UUID | None = None
    # Livrable en cours d'écriture : son titre, sa version et son statut remplissent {{document.…}}
    doc_id: uuid.UUID | None = None
    lang: Literal["fr", "en"] | None = None
    tz: str | None = Field(default=None, max_length=64)


class PreviewOut(BaseModel):
    blocks: list[dict]
    unknown: list[str]


class RevisionOut(BaseModel):
    id: uuid.UUID
    number: int
    doc_version: str
    title: str
    note: str | None = None
    created_by: str | None = None
    created_at: datetime


class DocOut(BaseModel):
    id: uuid.UUID
    version: int
    project_id: uuid.UUID
    template_id: uuid.UUID | None = None
    kind: str
    kind_label: str
    title: str
    lang: str
    body: str
    status: str
    doc_version: str
    change_id: uuid.UUID | None = None
    change_ref: str | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None
    revisions: list[RevisionOut] = []


class DocList(BaseModel):
    items: list[DocOut]
    can_edit: bool


class DocIn(BaseModel):
    template_id: uuid.UUID
    title: str | None = Field(default=None, min_length=1, max_length=200)
    change_id: uuid.UUID | None = None


class DocPatch(BaseModel):
    version: int
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=MAX_BODY)
    status: DocStatus | None = None
    doc_version: str | None = Field(default=None, min_length=1, max_length=16, pattern=r"^[0-9A-Za-z._-]+$")
    lang: Literal["fr", "en"] | None = None
    change_id: uuid.UUID | None = None


class DeliverIn(BaseModel):
    doc_version: str | None = Field(default=None, min_length=1, max_length=16, pattern=r"^[0-9A-Za-z._-]+$")
    note: str | None = Field(default=None, max_length=2000)


# --- Modèles ------------------------------------------------------------------------------------


async def ensure_builtins(db: AsyncSession) -> None:
    """Installe les modèles d'origine qui manquent (nouvelle installation ou nouveau modèle)."""
    have = set((await db.execute(select(DocTemplate.builtin).where(DocTemplate.builtin.is_not(None)))).scalars())
    missing = [k for k in BUILTIN if k not in have]
    for key in missing:
        kind, lang, name, description, body = BUILTIN[key]
        db.add(DocTemplate(kind=kind, lang=lang, name=name, description=description, body=body, builtin=key))
    if missing:
        await db.commit()


def _template_out(t: DocTemplate, lang: str) -> TemplateOut:
    origin = BUILTIN.get(t.builtin or "")
    return TemplateOut(
        id=t.id,
        version=t.version,
        kind=t.kind,
        kind_label=KIND_LABEL.get(lang, KIND_LABEL["fr"]).get(t.kind, t.kind),
        name=t.name,
        lang=t.lang,
        description=t.description,
        body=t.body,
        builtin=t.builtin,
        modified=bool(origin) and (t.body != origin[4] or t.name != origin[2] or t.description != origin[3]),
    )


@router.get("/doc-templates", response_model=list[TemplateOut])
async def list_templates(request: Request, _: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await ensure_builtins(db)
    lang = request_lang(request)
    rows = (await db.execute(select(DocTemplate))).scalars().all()
    order = {k: i for i, k in enumerate(KINDS)}
    return [
        _template_out(t, lang)
        for t in sorted(rows, key=lambda t: (t.lang != lang, order.get(t.kind, 99), t.name.lower()))
    ]


@router.get("/doc-templates/fields", response_model=list[FieldOut])
async def list_fields(request: Request, _: User = Depends(current_user)):
    lang = request_lang(request)
    return [FieldOut(key=k, kind=kind, label=en if lang == "en" else fr) for k, kind, fr, en in FIELDS]


async def _template_record(db, user, request, action: str, t: DocTemplate) -> None:
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type="doc_template",
        object_id=t.id,
        after={"name": t.name, "kind": t.kind, "lang": t.lang, "builtin": t.builtin},
    )


@router.post("/doc-templates", response_model=TemplateOut, status_code=201)
async def create_template(
    body: TemplateIn, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    count = (await db.execute(select(func.count()).select_from(DocTemplate))).scalar_one()
    if count >= MAX_TEMPLATES:
        raise HTTPException(422, "Trop de modèles de livrables")
    t = DocTemplate(
        kind=body.kind,
        name=body.name.strip(),
        lang=body.lang,
        description=(body.description or "").strip() or None,
        body=body.body,
        created_by=admin.id,
    )
    db.add(t)
    await db.flush()
    await _template_record(db, admin, request, "create", t)
    await db.commit()
    return _template_out(t, request_lang(request))


async def _template(db: AsyncSession, template_id: uuid.UUID) -> DocTemplate:
    t = await db.get(DocTemplate, template_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle de livrable introuvable")
    return t


@router.patch("/doc-templates/{template_id}", response_model=TemplateOut)
async def update_template(
    template_id: uuid.UUID,
    body: TemplatePatch,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    t = await _template(db, template_id)
    if body.version != t.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le modèle a été modifié entre-temps, rechargez-le")
    for key, value in body.model_dump(exclude_unset=True, exclude={"version"}).items():
        if value is None and key != "description":
            continue
        if t.builtin and key in ("kind", "lang"):
            # Un modèle d'origine garde son type et sa langue : c'est ce qui le désigne.
            continue
        if isinstance(value, str) and key in ("name", "description"):
            value = value.strip() or None
            if key == "name" and value is None:
                continue
        setattr(t, key, value)
    t.version += 1
    await _template_record(db, admin, request, "update", t)
    await db.commit()
    return _template_out(t, request_lang(request))


@router.post("/doc-templates/{template_id}/reset", response_model=TemplateOut)
async def reset_template(
    template_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    t = await _template(db, template_id)
    if not t.builtin or t.builtin not in BUILTIN:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seul un modèle d'origine se rétablit")
    _, _, t.name, t.description, t.body = BUILTIN[t.builtin]
    t.version += 1
    await _template_record(db, admin, request, "reset", t)
    await db.commit()
    return _template_out(t, request_lang(request))


@router.delete("/doc-templates/{template_id}", status_code=204)
async def delete_template(
    template_id: uuid.UUID, request: Request, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    t = await _template(db, template_id)
    if t.builtin:
        raise HTTPException(status.HTTP_409_CONFLICT, "Un modèle d'origine ne se supprime pas : rétablissez-le")
    await _template_record(db, admin, request, "delete", t)
    await db.delete(t)
    await db.commit()


@router.post("/doc-templates/preview", response_model=PreviewOut)
async def preview_template(
    body: PreviewIn, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    """Aperçu d'un texte de modèle rempli avec une intervention que la personne peut voir."""
    project = await _visible_project(db, body.project_id, user)
    change = await _change(db, project.id, body.change_id)
    lang = body.lang or request_lang(request)
    doc = await _doc(db, project.id, body.doc_id) if body.doc_id else None
    names = await _names(db, {doc.updated_by, doc.created_by}) if doc else {}
    values = _doc_values(doc, lang, user, names)
    ctx = await gather(db, project, lang, report.zone(body.tz), doc=values, change=change)
    out = render(body.body, ctx)
    return PreviewOut(blocks=out.blocks, unknown=out.unknown)


async def _visible_project(db: AsyncSession, project_id: uuid.UUID, user: User) -> Project:
    project = await db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    if await project_role(db, project_id, user) is None and not admin_bypass(user):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Projet introuvable")
    return project


async def _change(db: AsyncSession, project_id: uuid.UUID, change_id: uuid.UUID | None) -> ChangeRequest | None:
    if change_id is None:
        return None
    ch = await db.get(ChangeRequest, change_id)
    if ch is None or ch.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demande de changement introuvable")
    return ch


# --- Livrables d'une intervention ---------------------------------------------------------------


def _doc_values(doc: ProjectDoc | None, lang: str, author: User | None, authors: dict | None = None) -> dict:
    L = tr(lang)
    if doc is None:
        return {
            "titre": "",
            "version": "0.1",
            "statut": L["docstatus"]["brouillon"],
            "auteur": author.display_name if author else "",
        }
    who = (authors or {}).get(doc.updated_by or doc.created_by) or (author.display_name if author else "")
    return {
        "titre": doc.title,
        "version": doc.doc_version,
        "statut": L["docstatus"].get(doc.status, doc.status),
        "auteur": who,
    }


async def _names(db: AsyncSession, ids: set) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(ids)))).all())


async def _doc_out(db: AsyncSession, d: ProjectDoc, lang: str) -> DocOut:
    revs = list(
        (
            await db.execute(
                select(ProjectDocRevision).where(ProjectDocRevision.doc_id == d.id).order_by(ProjectDocRevision.number)
            )
        ).scalars()
    )
    names = await _names(db, {d.updated_by} | {r.created_by for r in revs})
    change = await db.get(ChangeRequest, d.change_id) if d.change_id else None
    return DocOut(
        id=d.id,
        version=d.version,
        project_id=d.project_id,
        template_id=d.template_id,
        kind=d.kind,
        kind_label=KIND_LABEL.get(lang, KIND_LABEL["fr"]).get(d.kind, d.kind),
        title=d.title,
        lang=d.lang,
        body=d.body,
        status=d.status,
        doc_version=d.doc_version,
        change_id=d.change_id,
        change_ref=f"RFC-{change.number:03d}" if change else None,
        updated_at=d.updated_at,
        updated_by=names.get(d.updated_by) if d.updated_by else None,
        revisions=[
            RevisionOut(
                id=r.id,
                number=r.number,
                doc_version=r.doc_version,
                title=r.title,
                note=r.note,
                created_by=names.get(r.created_by) if r.created_by else None,
                created_at=r.created_at,
            )
            for r in revs
        ],
    )


async def _can_edit(db: AsyncSession, project_id: uuid.UUID, user: User) -> bool:
    role = await project_role(db, project_id, user)
    return is_allowed(role, Action.manage_deliverables, is_admin=admin_bypass(user))


async def _doc(db: AsyncSession, project_id: uuid.UUID, doc_id: uuid.UUID) -> ProjectDoc:
    d = await db.get(ProjectDoc, doc_id)
    if d is None or d.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Livrable introuvable")
    return d


async def _doc_record(db, user, request, action: str, d: ProjectDoc, **after) -> None:
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action=action,
        object_type="project_doc",
        object_id=d.id,
        after={"project_id": str(d.project_id), "title": d.title, "kind": d.kind, "status": d.status, **after},
    )


@router.get("/projects/{project_id}/docs", response_model=DocList)
async def list_docs(
    project_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    lang = request_lang(request)
    rows = (
        await db.execute(select(ProjectDoc).where(ProjectDoc.project_id == project_id).order_by(ProjectDoc.created_at))
    ).scalars()
    return DocList(items=[await _doc_out(db, d, lang) for d in rows], can_edit=await _can_edit(db, project_id, user))


@router.post("/projects/{project_id}/docs", response_model=DocOut, status_code=201)
async def create_doc(
    project_id: uuid.UUID,
    body: DocIn,
    request: Request,
    user: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    count = (
        await db.execute(select(func.count()).select_from(ProjectDoc).where(ProjectDoc.project_id == project_id))
    ).scalar_one()
    if count >= MAX_DOCS:
        raise HTTPException(422, "Trop de livrables sur cette intervention")
    t = await _template(db, body.template_id)
    change = await _change(db, project_id, body.change_id)
    lang = t.lang
    title = (body.title or "").strip()
    if not title:
        title = t.name if not change else f"{t.name} {change.number:03d}"
    d = ProjectDoc(
        project_id=project_id,
        template_id=t.id,
        kind=t.kind,
        title=title[:200],
        lang=lang,
        body=t.body,
        status="brouillon",
        doc_version="0.1",
        change_id=change.id if change else None,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(d)
    await db.flush()
    await _doc_record(db, user, request, "create", d, template=t.name)
    await db.commit()
    return await _doc_out(db, d, request_lang(request))


@router.patch("/projects/{project_id}/docs/{doc_id}", response_model=DocOut)
async def update_doc(
    project_id: uuid.UUID,
    doc_id: uuid.UUID,
    body: DocPatch,
    request: Request,
    user: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    d = await _doc(db, project_id, doc_id)
    if body.version != d.version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Le livrable a été modifié entre-temps, rechargez-le")
    fields = body.model_dump(exclude_unset=True, exclude={"version"})
    if "change_id" in fields:
        cid = fields.pop("change_id")
        d.change_id = (await _change(db, project_id, cid)).id if cid else None
    for key, value in fields.items():
        if value is None:
            continue
        setattr(d, key, value.strip() if key in ("title", "doc_version") else value)
    d.updated_by = user.id
    d.version += 1
    await _doc_record(db, user, request, "update", d, fields=sorted(body.model_fields_set - {"version"}))
    await db.commit()
    return await _doc_out(db, d, request_lang(request))


@router.delete("/projects/{project_id}/docs/{doc_id}", status_code=204)
async def delete_doc(
    project_id: uuid.UUID,
    doc_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    d = await _doc(db, project_id, doc_id)
    await _doc_record(db, user, request, "delete", d)
    await db.delete(d)
    await db.commit()


async def _rendered(db: AsyncSession, project: Project, d: ProjectDoc, user: User, tz: str | None):
    change = await db.get(ChangeRequest, d.change_id) if d.change_id else None
    names = await _names(db, {d.updated_by, d.created_by})
    ctx = await gather(db, project, d.lang, report.zone(tz), doc=_doc_values(d, d.lang, user, names), change=change)
    return render(d.body, ctx), names


@router.get("/projects/{project_id}/docs/{doc_id}/preview", response_model=PreviewOut)
async def preview_doc(
    project_id: uuid.UUID,
    doc_id: uuid.UUID,
    tz: str | None = Query(default=None, max_length=64),
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(Project, project_id)
    d = await _doc(db, project_id, doc_id)
    out, _ = await _rendered(db, project, d, user, tz)
    return PreviewOut(blocks=out.blocks, unknown=out.unknown)


@router.post("/projects/{project_id}/docs/{doc_id}/deliver", response_model=DocOut)
async def deliver_doc(
    project_id: uuid.UUID,
    doc_id: uuid.UUID,
    body: DeliverIn,
    request: Request,
    tz: str | None = Query(default=None, max_length=64),
    user: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    """Fige le document tel qu'il est rendu maintenant et le marque « livré »."""
    project = await db.get(Project, project_id)
    d = await _doc(db, project_id, doc_id)
    last = (
        await db.execute(select(func.max(ProjectDocRevision.number)).where(ProjectDocRevision.doc_id == d.id))
    ).scalar_one()
    if (last or 0) >= MAX_REVISIONS:
        raise HTTPException(422, "Trop de versions livrées pour ce livrable")
    if body.doc_version:
        d.doc_version = body.doc_version.strip()
    d.status = "livre"
    d.updated_by = user.id
    out, _ = await _rendered(db, project, d, user, tz)
    if out.unknown:
        raise HTTPException(422, "Le texte contient des champs inconnus : corrigez-les avant de livrer")
    rev = ProjectDocRevision(
        doc_id=d.id,
        number=(last or 0) + 1,
        doc_version=d.doc_version,
        title=d.title,
        note=(body.note or "").strip() or None,
        blocks=out.blocks,
        created_by=user.id,
        created_at=datetime.now(UTC),
    )
    db.add(rev)
    d.version += 1
    await _doc_record(db, user, request, "deliver", d, doc_version=d.doc_version, revision=rev.number)
    await db.commit()
    return await _doc_out(db, d, request_lang(request))


@router.get("/projects/{project_id}/docs/{doc_id}/file")
async def download_doc(
    project_id: uuid.UUID,
    doc_id: uuid.UUID,
    request: Request,
    fmt: Fmt = Query(default="pdf", alias="format"),
    revision: int | None = Query(default=None, ge=1),
    theme: str | None = Query(default=None, max_length=80),
    tz: str | None = Query(default=None, max_length=64),
    user: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(Project, project_id)
    d = await _doc(db, project_id, doc_id)
    names = await _names(db, {d.updated_by, d.created_by})
    lang = d.lang
    L = tr(lang)
    title, version, status_label = d.title, d.doc_version, L["docstatus"].get(d.status, d.status)
    stamp = datetime.now(UTC)
    if revision is not None:
        rev = (
            await db.execute(
                select(ProjectDocRevision).where(
                    ProjectDocRevision.doc_id == d.id, ProjectDocRevision.number == revision
                )
            )
        ).scalar_one_or_none()
        if rev is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Version livrée introuvable")
        blocks, title, version = rev.blocks, rev.title, rev.doc_version
        status_label, stamp = L["docstatus"]["livre"], rev.created_at
        author = names.get(rev.created_by) or (await _names(db, {rev.created_by})).get(rev.created_by, "")
    else:
        out, names = await _rendered(db, project, d, user, tz)
        blocks = out.blocks
        author = names.get(d.updated_by or d.created_by) or user.display_name
    pick = await choice.resolve_choice(db, theme=theme)
    branding = await custom.load(db, "branding")
    meta = out_pdf.Meta(
        title=title,
        kind_label=KIND_LABEL.get(lang, KIND_LABEL["fr"]).get(d.kind, d.kind),
        project=f"{project.code} · {project.title}",
        version=version,
        status=status_label,
        date=fmt_date(stamp, lang, report.zone(tz), with_time=False),
        author=author or "",
        app_name=branding.app_name,
        logo=branding.logo,
        labels=LABELS.get(lang, LABELS["fr"]),
    )
    builder = out_pdf.build if fmt == "pdf" else out_docx.build
    try:
        content = await run_in_threadpool(builder, blocks, meta, pick.look)
    except OSError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le moteur PDF n'est pas disponible sur ce serveur : relancez l'installateur pour le mettre en place",
        ) from None
    await _doc_record(db, user, request, f"download_{fmt}", d, revision=revision, size=len(content), theme=pick.label)
    await db.commit()
    safe_code = re.sub(r"[^A-Za-z0-9_-]", "_", project.code)
    safe_title = re.sub(r"[^A-Za-z0-9_-]+", "-", _ascii(title)).strip("-")[:60] or d.kind
    name = f"{safe_code}-{safe_title}-v{re.sub(r'[^0-9A-Za-z._-]', '_', version)}.{fmt}"
    return Response(
        content,
        media_type=MEDIA[fmt],
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
