"""Portail client : une vue en lecture seule d'une intervention, pour le client.

Côté équipe (chef de projet) : créer des accès invités, publier des documents.
Côté client : un lien /portail#<jeton>, un mot de passe facultatif, puis l'avancement, les
phases, les jalons, les recettes et les documents publiés. Rien d'interne : ni personnes, ni
check-lists, ni adressage, ni journal. Un accès « signataire » peut trancher les recettes.

Le jeton du lien n'est gardé qu'en empreinte. Une fois le lien ouvert, le navigateur garde un
cookie de session chiffré (SameSite=Strict) qui porte l'identifiant de l'accès : à chaque appel,
on revérifie que l'accès existe, n'est pas révoqué et n'a pas expiré.
"""

import hashlib
import json
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import acceptance as rules
from .. import audit, bruteforce, notify, report, secretbox
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, require
from ..exports.data import progress, to_pct
from ..i18n import request_lang
from ..models import (
    Acceptance,
    AcceptanceReserve,
    AcceptanceState,
    NodeKind,
    PlanNode,
    PortalAccess,
    PortalDocument,
    Project,
    User,
)
from ..security import Action, hash_password, token_digest, verify_password
from ..sso import settings as sso_settings
from . import acceptance as acc_router

team = APIRouter(prefix="/projects", tags=["portail"])
guest = APIRouter(prefix="/portal", tags=["portail"])

COOKIE = "mm_portal"
PURPOSE = "portal-session"
SESSION_HOURS = 8
MAX_DOC = 20 * 1024 * 1024
MAX_FAILURES = 5
LOCK = timedelta(minutes=15)
MIMES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".vsdx": "application/vnd.ms-visio.drawing",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".zip": "application/zip",
}
# Signatures de début de fichier : un .pdf qui n'est pas un PDF est refusé
MAGIC = {
    ".pdf": [b"%PDF-"],
    ".png": [b"\x89PNG"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".docx": [b"PK\x03\x04"],
    ".xlsx": [b"PK\x03\x04"],
    ".pptx": [b"PK\x03\x04"],
    ".odt": [b"PK\x03\x04"],
    ".ods": [b"PK\x03\x04"],
    ".vsdx": [b"PK\x03\x04"],
    ".zip": [b"PK\x03\x04"],
}


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _cookie() -> str:
    return f"__Host-{COOKIE}" if get_settings().cookie_secure else COOKIE


def _active(a: PortalAccess) -> bool:
    return a.revoked_at is None and _aware(a.expires_at) > _now()


async def _base(db: AsyncSession, request: Request) -> str:
    return sso_settings.base_url(await sso_settings.load(db), str(request.base_url))


# --- Côté équipe -------------------------------------------------------------------------------


class AccessOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None
    company: str | None
    can_sign: bool
    show_phases: bool
    has_password: bool
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime | None
    last_seen_at: datetime | None
    active: bool


class AccessCreated(AccessOut):
    # Montré une seule fois : le jeton n'est gardé qu'en empreinte
    link: str


class DocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    filename: str
    mime: str
    size: int
    published: bool
    created_at: datetime | None


class PortalOut(BaseModel):
    accesses: list[AccessOut]
    documents: list[DocumentOut]
    base_url: str


class AccessIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    company: str | None = Field(default=None, max_length=120)
    can_sign: bool = False
    show_phases: bool = True
    days: int = Field(default=30, ge=1, le=365)
    password: str | None = Field(default=None, min_length=12, max_length=128)


class AccessPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    company: str | None = Field(default=None, max_length=120)
    can_sign: bool | None = None
    show_phases: bool | None = None
    days: int | None = Field(default=None, ge=1, le=365)
    # "" retire le mot de passe
    password: str | None = Field(default=None, max_length=128)


def _access_out(a: PortalAccess) -> AccessOut:
    return AccessOut(
        id=a.id,
        name=a.name,
        email=a.email,
        company=a.company,
        can_sign=a.can_sign,
        show_phases=a.show_phases,
        has_password=bool(a.password_hash),
        expires_at=_aware(a.expires_at),
        revoked_at=_aware(a.revoked_at),
        created_at=_aware(a.created_at),
        last_seen_at=_aware(a.last_seen_at),
        active=_active(a),
    )


def _doc_out(d: PortalDocument) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        title=d.title,
        filename=d.filename,
        mime=d.mime,
        size=d.size,
        published=d.published,
        created_at=_aware(d.created_at),
    )


async def _portal(db: AsyncSession, request: Request, project_id: uuid.UUID) -> PortalOut:
    accesses = (
        (
            await db.execute(
                select(PortalAccess)
                .where(PortalAccess.project_id == project_id)
                .order_by(PortalAccess.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    docs = (
        (
            await db.execute(
                select(PortalDocument)
                .where(PortalDocument.project_id == project_id)
                .order_by(PortalDocument.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return PortalOut(
        accesses=[_access_out(a) for a in accesses],
        documents=[_doc_out(d) for d in docs],
        base_url=await _base(db, request),
    )


@team.get("/{project_id}/portal", response_model=PortalOut)
async def get_portal(
    project_id: uuid.UUID,
    request: Request,
    _: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    return await _portal(db, request, project_id)


def _link(base: str, token: str) -> str:
    # Jeton après # : il n'apparaît ni dans les journaux du serveur, ni dans l'en-tête Referer
    return f"{base}/portail#{token}"


@team.post("/{project_id}/portal/accesses", response_model=AccessCreated, status_code=201)
async def create_access(
    project_id: uuid.UUID,
    body: AccessIn,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    token = secrets.token_urlsafe(32)
    a = PortalAccess(
        project_id=project_id,
        token_hash=token_digest(token),
        name=body.name.strip(),
        email=body.email.lower() if body.email else None,
        company=(body.company or "").strip() or None,
        password_hash=hash_password(body.password) if body.password else None,
        can_sign=body.can_sign,
        show_phases=body.show_phases,
        expires_at=_now() + timedelta(days=body.days),
        created_by=user.id,
        created_at=_now(),
    )
    db.add(a)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="portal_access",
        object_type="project",
        object_id=project_id,
        after={"access": str(a.id), "name": a.name, "can_sign": a.can_sign, "days": body.days},
    )
    await db.commit()
    return AccessCreated(**_access_out(a).model_dump(), link=_link(await _base(db, request), token))


async def _access(db: AsyncSession, project_id: uuid.UUID, access_id: uuid.UUID) -> PortalAccess:
    a = await db.get(PortalAccess, access_id)
    if a is None or a.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Accès introuvable")
    return a


@team.patch("/{project_id}/portal/accesses/{access_id}", response_model=AccessOut)
async def patch_access(
    project_id: uuid.UUID,
    access_id: uuid.UUID,
    body: AccessPatch,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    a = await _access(db, project_id, access_id)
    if body.name is not None:
        a.name = body.name.strip()
    if body.company is not None:
        a.company = body.company.strip() or None
    if body.can_sign is not None:
        a.can_sign = body.can_sign
    if body.show_phases is not None:
        a.show_phases = body.show_phases
    if body.days is not None:
        a.expires_at = _now() + timedelta(days=body.days)
    if body.password is not None:
        if body.password and len(body.password) < 12:
            raise HTTPException(422, "Mot de passe du portail : 12 caractères au moins")
        a.password_hash = hash_password(body.password) if body.password else None
        a.session_version = (a.session_version or 0) + 1
        a.failed, a.locked_until = 0, None
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="portal_access",
        object_type="project",
        object_id=project_id,
        after={"access": str(a.id), "changed": sorted(body.model_dump(exclude_none=True, exclude={"password"}))},
    )
    await db.commit()
    return _access_out(a)


@team.post("/{project_id}/portal/accesses/{access_id}/link", response_model=AccessCreated)
async def new_link(
    project_id: uuid.UUID,
    access_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    """Nouveau lien (l'ancien cesse aussitôt de fonctionner). Rouvre un accès révoqué."""
    a = await _access(db, project_id, access_id)
    token = secrets.token_urlsafe(32)
    a.token_hash, a.revoked_at, a.failed, a.locked_until = token_digest(token), None, 0, None
    if _aware(a.expires_at) <= _now():
        a.expires_at = _now() + timedelta(days=30)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="portal_access",
        object_type="project",
        object_id=project_id,
        after={"access": str(a.id), "new_link": True},
    )
    await db.commit()
    return AccessCreated(**_access_out(a).model_dump(), link=_link(await _base(db, request), token))


@team.post("/{project_id}/portal/accesses/{access_id}/revoke", response_model=AccessOut)
async def revoke_access(
    project_id: uuid.UUID,
    access_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.manage_members)),
    db: AsyncSession = Depends(get_db),
):
    a = await _access(db, project_id, access_id)
    a.revoked_at = _now()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="portal_revoke",
        object_type="project",
        object_id=project_id,
        after={"access": str(a.id), "name": a.name},
    )
    await db.commit()
    return _access_out(a)


def _ext(filename: str) -> str:
    m = re.search(r"\.[A-Za-z0-9]{1,5}$", filename)
    return m.group(0).lower() if m else ""


def _safe_name(filename: str) -> str:
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return re.sub(r"[^\w.() -]", "_", base).strip()[:200] or "document"


@team.post("/{project_id}/portal/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    project_id: uuid.UUID,
    request: Request,
    filename: str = Query(..., max_length=200),
    title: str | None = Query(None, max_length=200),
    user: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    """Le fichier est le corps de la requête (application/octet-stream), 20 Mo au plus."""
    ext = _ext(filename)
    if ext not in MIMES:
        raise HTTPException(422, "Type de fichier refusé (PDF, Office, OpenDocument, image, texte ou zip)")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_DOC:
            raise HTTPException(413, "Document trop volumineux (20 Mo au maximum)")
    if not body:
        raise HTTPException(422, "Fichier vide")
    if ext in MAGIC and not any(bytes(body[:8]).startswith(m) for m in MAGIC[ext]):
        raise HTTPException(422, "Le contenu du fichier ne correspond pas à son extension")
    if ext == ".svg" and re.search(rb"<script|javascript:|on\w+\s*=", bytes(body), re.IGNORECASE):
        raise HTTPException(422, "Image SVG refusée : elle contient du script")
    name = _safe_name(filename)
    d = PortalDocument(
        project_id=project_id,
        title=(title or "").strip()[:200] or re.sub(r"\.[^.]+$", "", name),
        filename=name,
        mime=MIMES[ext],
        size=len(body),
        sha256=hashlib.sha256(body).hexdigest(),
        content=bytes(body),
        published=True,
        uploaded_by=user.id,
        created_at=_now(),
    )
    db.add(d)
    await db.flush()
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="portal_document",
        object_type="project",
        object_id=project_id,
        after={"document": str(d.id), "filename": d.filename, "size": d.size, "sha256": d.sha256},
    )
    await db.commit()
    return _doc_out(d)


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    published: bool | None = None


async def _document(db: AsyncSession, project_id: uuid.UUID, document_id: uuid.UUID) -> PortalDocument:
    d = await db.get(PortalDocument, document_id)
    if d is None or d.project_id != project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document introuvable")
    return d


@team.patch("/{project_id}/portal/documents/{document_id}", response_model=DocumentOut)
async def patch_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    body: DocumentPatch,
    _: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    d = await _document(db, project_id, document_id)
    if body.title is not None:
        d.title = body.title.strip()
    if body.published is not None:
        d.published = body.published
    await db.commit()
    return _doc_out(d)


@team.delete("/{project_id}/portal/documents/{document_id}", status_code=204)
async def delete_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(require(Action.manage_deliverables)),
    db: AsyncSession = Depends(get_db),
):
    d = await _document(db, project_id, document_id)
    await audit.record(
        db,
        user_id=user.id,
        ip=client_ip(request),
        action="portal_document_delete",
        object_type="project",
        object_id=project_id,
        after={"document": str(d.id), "filename": d.filename},
    )
    await db.delete(d)
    await db.commit()


def _download(d: PortalDocument) -> Response:
    safe = re.sub(r"[^A-Za-z0-9._() -]", "_", d.filename) or "document"
    return Response(
        d.content,
        media_type=d.mime,
        # Toujours en pièce jointe : jamais affiché dans la page (la CSP générale reste stricte)
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


@team.get("/{project_id}/portal/documents/{document_id}/file")
async def team_download(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    _: User = Depends(require(Action.view)),
    db: AsyncSession = Depends(get_db),
):
    return _download(await _document(db, project_id, document_id))


# --- Côté client -------------------------------------------------------------------------------


class SessionIn(BaseModel):
    token: str = Field(min_length=20, max_length=128)
    password: str | None = Field(default=None, max_length=128)


class Me(BaseModel):
    name: str
    company: str | None
    can_sign: bool
    expires_at: datetime
    project_code: str
    project_title: str


async def _guest(request: Request, db: AsyncSession = Depends(get_db)) -> PortalAccess:
    raw = request.cookies.get(_cookie())
    data = secretbox.decrypt(raw or "", PURPOSE, ttl=SESSION_HOURS * 3600) if raw and len(raw) < 1000 else None
    if not data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Accès au portail requis")
    info = json.loads(data)
    a = await db.get(PortalAccess, uuid.UUID(info["a"]))
    # Lien renouvelé depuis : l'ancienne session tombe avec l'ancien jeton
    if (
        a is None
        or not _active(a)
        or a.token_hash != info.get("h")
        # Mot de passe changé, déconnexion : les cookies déjà remis ne valent plus rien
        or info.get("v", 0) != (a.session_version or 0)
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Accès au portail expiré ou retiré")
    project = await db.get(Project, a.project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Accès au portail expiré ou retiré")
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.headers.get("X-Portal") != "1":
        # En plus de SameSite=Strict et du contrôle d'origine : une requête de formulaire venue
        # d'un autre site ne peut pas poser cet en-tête.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "En-tête X-Portal manquant")
    now = _now()
    if a.last_seen_at is None or now - _aware(a.last_seen_at) > timedelta(minutes=1):
        a.last_seen_at = now
        await db.commit()
    return a


@guest.post("/session", response_model=Me)
async def open_portal(body: SessionIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    ip = client_ip(request)
    wait = await bruteforce.ip_wait(db, ip)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            bruteforce.wait_message(wait),
            headers={"Retry-After": bruteforce.retry_after(wait)},
        )
    a = (
        await db.execute(select(PortalAccess).where(PortalAccess.token_hash == token_digest(body.token)))
    ).scalar_one_or_none()
    if a is None or not _active(a):
        await bruteforce.record(db, "portal:?", ip, "failed", source="portal")
        await db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Lien invalide, expiré ou retiré")
    if a.locked_until and _aware(a.locked_until) > _now():
        secs = int((_aware(a.locked_until) - _now()).total_seconds()) + 1
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, bruteforce.wait_message(secs), headers={"Retry-After": str(secs)}
        )
    if a.password_hash:
        if not body.password:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, {"code": "password_required"})
        if not verify_password(body.password, a.password_hash):
            # Compteur incrémenté en base en une seule requête : des essais lancés en parallèle
            # ne passent pas entre deux lectures.
            failed = (
                await db.execute(
                    update(PortalAccess)
                    .where(PortalAccess.id == a.id)
                    .values(failed=func.coalesce(PortalAccess.failed, 0) + 1)
                    .returning(PortalAccess.failed)
                    .execution_options(synchronize_session=False)
                )
            ).scalar_one()
            if failed >= MAX_FAILURES:
                await db.execute(
                    update(PortalAccess)
                    .where(PortalAccess.id == a.id)
                    .values(locked_until=_now() + LOCK, failed=0)
                    .execution_options(synchronize_session=False)
                )
            await bruteforce.record(db, f"portal:{a.id}", ip, "failed", source="portal")
            await audit.record(
                db,
                user_id=None,
                ip=ip,
                action="portal_login_failed",
                object_type="project",
                object_id=a.project_id,
                after={"access": str(a.id)},
            )
            await db.commit()
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, {"code": "password_required", "wrong": True})
    a.failed, a.locked_until, a.last_seen_at = 0, None, _now()
    project = await db.get(Project, a.project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Lien invalide, expiré ou retiré")
    await audit.record(
        db,
        user_id=None,
        ip=ip,
        action="portal_open",
        object_type="project",
        object_id=a.project_id,
        after={"access": str(a.id), "name": a.name},
    )
    await db.commit()
    cookie = secretbox.encrypt(json.dumps({"a": str(a.id), "h": a.token_hash, "v": a.session_version or 0}), PURPOSE)
    response.set_cookie(
        _cookie(),
        cookie,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="strict",
        max_age=SESSION_HOURS * 3600,
        path="/",
    )
    return Me(
        name=a.name,
        company=a.company,
        can_sign=a.can_sign,
        expires_at=_aware(a.expires_at),
        project_code=project.code,
        project_title=project.title,
    )


@guest.post("/logout", status_code=204)
async def close_portal(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Déconnexion : le cookie est effacé et toutes les sessions ouvertes avec ce lien sont
    closes (une copie du cookie ne sert plus)."""
    raw = request.cookies.get(_cookie())
    data = secretbox.decrypt(raw or "", PURPOSE, ttl=SESSION_HOURS * 3600) if raw and len(raw) < 1000 else None
    if data:
        try:
            info = json.loads(data)
            a = await db.get(PortalAccess, uuid.UUID(info["a"]))
        except (ValueError, KeyError, TypeError):
            a = None
        if a is not None and a.token_hash == info.get("h") and info.get("v", 0) == (a.session_version or 0):
            a.session_version = (a.session_version or 0) + 1
            await db.commit()
    response.delete_cookie(_cookie(), path="/", secure=get_settings().cookie_secure, httponly=True)


class Phase(BaseModel):
    id: uuid.UUID
    title: str
    kind: str
    status: str
    pct: int
    start_at: datetime | None
    end_at: datetime | None
    color: str | None


class ReserveView(BaseModel):
    label: str
    severity: str
    due_at: datetime | None
    lifted: bool


class AcceptanceView(BaseModel):
    id: uuid.UUID
    scope: str | None
    kind: str
    state: str
    round: int
    requested_at: datetime | None
    request_note: str | None
    decided_at: datetime | None
    decided_by: str | None
    decision_comment: str | None
    reserves: list[ReserveView]
    can_sign: bool


class Overview(BaseModel):
    me: Me
    status: str
    pct: int
    window_start: datetime | None
    window_end: datetime | None
    phases: list[Phase]
    milestones: list[Phase]
    acceptances: list[AcceptanceView]
    documents: list[DocumentOut]
    counts: dict[str, int]


def _end(n: PlanNode) -> datetime | None:
    if n.start_at and n.duration_min:
        return _aware(n.start_at) + timedelta(minutes=n.duration_min)
    return _aware(n.due_at)


@guest.get("/overview", response_model=Overview)
async def overview(a: PortalAccess = Depends(_guest), db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, a.project_id)
    nodes = list(
        (await db.execute(select(PlanNode).where(PlanNode.project_id == project.id).order_by(PlanNode.position)))
        .scalars()
        .all()
    )
    ratios = progress(nodes)
    ids = {n.id for n in nodes}
    roots = [n for n in nodes if n.parent_id not in ids]
    w = sum(max(n.weight or 0, 0) for n in roots)
    if w:
        global_ratio = sum(max(n.weight or 0, 0) * ratios[n.id][0] for n in roots) / w
    else:
        global_ratio = sum(ratios[n.id][0] for n in roots) / len(roots) if roots else 0.0

    def view(n: PlanNode) -> Phase:
        ratio, state = ratios[n.id]
        return Phase(
            id=n.id,
            title=n.title,
            kind=n.kind.value,
            status=state,
            pct=to_pct(ratio),
            start_at=_aware(n.start_at),
            end_at=_end(n),
            color=n.color,
        )

    phases: list[Phase] = []
    if a.show_phases:
        chosen = [n for n in nodes if n.kind == NodeKind.phase]
        if not chosen:
            # Pas de phase déclarée : les branches principales de la carte (sous la racine unique)
            chosen = roots
            if len(roots) == 1:
                chosen = [n for n in nodes if n.parent_id == roots[0].id] or roots
        phases = [view(n) for n in chosen[:60]]
    # La racine de la carte (l'intervention elle-même) n'est pas un jalon
    milestones = [view(n) for n in nodes if (n.kind == NodeKind.jalon or n.is_key_point) and n not in roots][:60]
    accs = (await db.execute(select(Acceptance).where(Acceptance.project_id == project.id))).scalars().all()
    by_id = {n.id: n for n in nodes}
    names = {}
    decided = {x.decided_by for x in accs if x.decided_by}
    if decided:
        names = dict((await db.execute(select(User.id, User.display_name).where(User.id.in_(decided)))).all())
    acc_views = []
    for x in sorted(accs, key=lambda x: (x.node_id is not None, _aware(x.requested_at) or _now())):
        node = by_id.get(x.node_id) if x.node_id else None
        acc_views.append(
            AcceptanceView(
                id=x.id,
                scope=node.title if node else None,
                kind=node.kind.value if node else "projet",
                state=x.state.value,
                round=x.round,
                requested_at=_aware(x.requested_at),
                request_note=x.request_note,
                decided_at=_aware(x.decided_at),
                decided_by=x.signed_name if x.decided_by_portal or not x.decided_by else names.get(x.decided_by),
                decision_comment=x.decision_comment,
                reserves=[
                    ReserveView(
                        label=r.label, severity=r.severity, due_at=_aware(r.due_at), lifted=r.lifted_at is not None
                    )
                    for r in x.reserves
                ],
                can_sign=a.can_sign and x.state == AcceptanceState.a_recetter,
            )
        )
    docs = (
        (
            await db.execute(
                select(PortalDocument)
                .where(PortalDocument.project_id == project.id, PortalDocument.published.is_(True))
                .order_by(PortalDocument.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    counts = {"total": len(nodes), "termine": sum(1 for n in nodes if ratios[n.id][1] == "termine")}
    counts["bloque"] = sum(1 for n in nodes if ratios[n.id][1] == "bloque")
    return Overview(
        me=Me(
            name=a.name,
            company=a.company,
            can_sign=a.can_sign,
            expires_at=_aware(a.expires_at),
            project_code=project.code,
            project_title=project.title,
        ),
        status=project.status.value,
        pct=to_pct(global_ratio),
        window_start=_aware(project.window_start),
        window_end=_aware(project.window_end),
        phases=phases,
        milestones=milestones,
        acceptances=acc_views,
        documents=[_doc_out(d) for d in docs],
        counts=counts,
    )


@guest.get("/documents/{document_id}")
async def guest_download(document_id: uuid.UUID, a: PortalAccess = Depends(_guest), db: AsyncSession = Depends(get_db)):
    d = await db.get(PortalDocument, document_id)
    if d is None or d.project_id != a.project_id or not d.published:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document introuvable")
    return _download(d)


@guest.get("/acceptance.pdf")
async def guest_pv(
    request: Request,
    lang: Literal["fr", "en"] | None = Query(None),
    tz: str | None = Query(None, max_length=64),
    a: PortalAccess = Depends(_guest),
    db: AsyncSession = Depends(get_db),
):
    """Procès-verbal de recette, le même que celui de l'équipe."""
    project = await db.get(Project, a.project_id)
    lang = lang or request_lang(request)
    data = await report.collect(db, project, lang)
    look = await report.settings_for_pdf(db, lang, None)
    page = report.render_html(data, **look, tz=report.zone(tz), only_pv=True)
    try:
        pdf = await run_in_threadpool(report.render_pdf, page)
    except OSError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Le moteur PDF n'est pas disponible sur ce serveur : relancez l'installateur pour le mettre en place",
        ) from None
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", project.code)
    prefix = "acceptance-record" if lang == "en" else "pv-recette"
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{prefix}-{safe}-{_now():%Y%m%d}.pdf"'},
    )


class SignIn(BaseModel):
    decision: Literal["valide", "reserves", "refuse"]
    # Nom et qualité de la personne qui signe, repris au procès-verbal
    signed_name: str = Field(min_length=2, max_length=160)
    comment: str | None = Field(default=None, max_length=4000)
    reserves: list[acc_router.ReserveIn] = Field(default_factory=list, max_length=acc_router.MAX_RESERVES)
    # Case « Je valide en connaissance de cause » cochée
    confirm: bool


@guest.post("/acceptances/{acceptance_id}/decision", response_model=AcceptanceView)
async def guest_sign(
    acceptance_id: uuid.UUID,
    body: SignIn,
    request: Request,
    background: BackgroundTasks,
    a: PortalAccess = Depends(_guest),
    db: AsyncSession = Depends(get_db),
):
    if not a.can_sign:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cet accès ne permet pas de signer la recette")
    if not body.confirm:
        raise HTTPException(422, "Cochez la case de confirmation pour signer")
    acc = await db.get(Acceptance, acceptance_id)
    if acc is None or acc.project_id != a.project_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recette introuvable")
    if acc.state != AcceptanceState.a_recetter:
        raise HTTPException(status.HTTP_409_CONFLICT, "La recette a déjà été tranchée")
    comment = (body.comment or "").strip() or None
    if body.decision == "refuse" and not comment:
        raise HTTPException(422, "Dites pourquoi la recette est refusée")
    if body.decision == "reserves" and not body.reserves and not acc.reserves_open:
        raise HTTPException(422, "Ajoutez au moins une réserve à lever")
    if body.decision != "reserves" and body.reserves:
        raise HTTPException(422, "Des réserves ne vont qu'avec « validé avec réserves »")
    start = len(acc.reserves)
    for i, r in enumerate(body.reserves):
        acc.reserves.append(
            AcceptanceReserve(
                position=start + i,
                label=r.label.strip(),
                severity=r.severity,
                due_at=r.due_at,
                created_by=None,
                created_at=rules.now(),
            )
        )
    signer = body.signed_name.strip()
    acc.state = AcceptanceState(body.decision)
    acc.decided_by, acc.decided_at, acc.decision_comment = None, rules.now(), comment
    acc.decided_by_portal, acc.signed_name = a.id, signer
    rules.log(acc, None, body.decision, comment, by_name=f"{signer} (client)", portal=str(a.id))
    await db.flush()
    outbox = notify.Outbox()
    actor = SimpleNamespace(id=None, display_name=f"{signer} (client)")
    who = await acc_router._people_to_tell(db, acc)
    key = "decided_body_comment" if comment else "decided_body"
    await acc_router._notify(db, outbox, acc, actor, who, f"decided_{body.decision}", key, comment=comment or "")
    await audit.record(
        db,
        user_id=None,
        ip=client_ip(request),
        action=body.decision,
        object_type="acceptance",
        object_id=acc.id,
        after={
            "node_id": str(acc.node_id) if acc.node_id else None,
            "state": acc.state.value,
            "portal": str(a.id),
            "signed_name": signer,
            "access_name": a.name,
            "reserves": len(body.reserves),
        },
    )
    await db.commit()
    background.add_task(outbox.flush)
    await db.refresh(acc)
    node = await db.get(PlanNode, acc.node_id) if acc.node_id else None
    return AcceptanceView(
        id=acc.id,
        scope=node.title if node else None,
        kind=node.kind.value if node else "projet",
        state=acc.state.value,
        round=acc.round,
        requested_at=_aware(acc.requested_at),
        request_note=acc.request_note,
        decided_at=_aware(acc.decided_at),
        decided_by=signer,
        decision_comment=acc.decision_comment,
        reserves=[
            ReserveView(label=r.label, severity=r.severity, due_at=_aware(r.due_at), lifted=r.lifted_at is not None)
            for r in acc.reserves
        ],
        can_sign=False,
    )
